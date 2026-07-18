from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import Dict, Iterable, List

from app.config import AppConfig
from app.models import Device, DeviceRuntimeState, ProbeResult, RoundOutcome
from app.monitoring.correlation import CorrelationEngine
from app.monitoring.incident_manager import IncidentManager
from app.monitoring.state_machine import StateMachine
from app.notifications.dispatcher import NotificationDispatcher
from app.probes.base import PingProbe
from app.storage.database import Database


ENVIRONMENT_ERRORS = {"PERMISSION_ERROR", "LOCAL_NETWORK_ERROR", "PROBE_INTERNAL_ERROR"}


class MonitorService:
    def __init__(self, config: AppConfig, database: Database, probe: PingProbe,
                 dispatcher: NotificationDispatcher) -> None:
        self.config = config
        self.database = database
        self.probe = probe
        self.dispatcher = dispatcher
        self.states: Dict[str, DeviceRuntimeState] = database.load_states()
        for device in config.devices:
            self.states.setdefault(device.id, DeviceRuntimeState(device.id))
        self.state_machine = StateMachine(
            config.probe.failure_threshold, config.probe.recovery_threshold
        )
        self.correlation = CorrelationEngine()
        self.incidents = IncidentManager(
            database, config.notifications.repeat_interval_minutes,
            config.notifications.notify_on_recovery,
        )
        self.semaphore = asyncio.Semaphore(config.probe.max_concurrency)
        self.logger = logging.getLogger(__name__)
        self.last_cleanup_monotonic = 0.0

    async def _probe_one(self, device: Device) -> ProbeResult:
        async with self.semaphore:
            return await self.probe.probe(device)

    async def probe_all(self) -> List[ProbeResult]:
        values = await asyncio.gather(
            *(self._probe_one(device) for device in self.config.devices),
            return_exceptions=True,
        )
        results = []
        now = datetime.now().astimezone()
        for device, value in zip(self.config.devices, values):
            if isinstance(value, Exception):
                value = ProbeResult(
                    device.id, now, False, self.config.probe.packets_per_round,
                    0, 100.0, error_type="PROBE_INTERNAL_ERROR",
                    error_message=str(value),
                )
            results.append(value)
        return results

    async def run_round(self, mutate: bool = True) -> RoundOutcome:
        started = time.monotonic()
        checked_at = datetime.now().astimezone()
        results = await self.probe_all()
        if not mutate:
            return RoundOutcome(checked_at, self.states.copy(), [], [])

        device_map = {item.id: item for item in self.config.devices}
        transitions = []
        environment_error_ids = {
            result.device_id for result in results
            if result.error_type in ENVIRONMENT_ERRORS
        }
        pause_incidents = (
            self.config.core_switch.id in environment_error_ids
            or len(environment_error_ids) > len(results) / 2
        )
        with self.database.transaction():
            for result in results:
                self.database.save_probe(result)
                if result.error_type in ENVIRONMENT_ERRORS:
                    self.logger.error(
                        "探测环境异常，不计为设备掉线: device=%s type=%s error=%s",
                        result.device_id, result.error_type, result.error_message,
                    )
                    continue
                device = device_map[result.device_id]
                transition = self.state_machine.apply(
                    self.states[result.device_id], result, device.maintenance
                )
                self.database.save_state(self.states[result.device_id])
                transitions.append(transition)
            if pause_incidents:
                decisions = []
                jobs = []
                self.logger.critical("探测环境异常，暂停本轮事件创建和恢复")
            else:
                decisions = self.correlation.evaluate(self.config, self.states)
                jobs = self.incidents.apply(decisions, checked_at)

        for transition in transitions:
            if transition.changed:
                self.logger.info("状态变化: device=%s %s -> %s", transition.device_id,
                                 transition.previous_status.value,
                                 transition.current_status.value)
        for job in jobs:
            await self.dispatcher.send(job)
        if time.monotonic() - self.last_cleanup_monotonic >= 86400:
            self.database.cleanup(30, self.config.storage.incident_retention_days)
            self.last_cleanup_monotonic = time.monotonic()
        elapsed = time.monotonic() - started
        success_count = sum(item.success for item in results)
        self.logger.info("检测轮次完成: success=%s total=%s elapsed=%.2fs",
                         success_count, len(results), elapsed)
        return RoundOutcome(checked_at, self.states.copy(), decisions, jobs)

    async def run_forever(self) -> None:
        if self.config.probe.startup_grace_seconds:
            self.logger.info("启动宽限期 %.1f 秒", self.config.probe.startup_grace_seconds)
            await asyncio.sleep(self.config.probe.startup_grace_seconds)
        next_tick = time.monotonic()
        while True:
            await self.run_round()
            next_tick += self.config.probe.interval_seconds
            delay = next_tick - time.monotonic()
            if delay <= 0:
                self.logger.warning("检测耗时超过周期，本轮不重叠，立即开始下一轮")
                next_tick = time.monotonic()
                continue
            await asyncio.sleep(delay)
