from __future__ import annotations

from typing import Dict, List

from app.config import AppConfig
from app.models import (
    DeviceRuntimeState,
    DeviceStatus,
    IncidentDecision,
    IncidentType,
)


class CorrelationEngine:
    def evaluate(self, config: AppConfig,
                 states: Dict[str, DeviceRuntimeState]) -> List[IncidentDecision]:
        decisions: List[IncidentDecision] = []
        core_offline = states[config.core_switch.id].status == DeviceStatus.OFFLINE
        if core_offline:
            decisions.append(IncidentDecision(
                key="core-path",
                incident_type=IncidentType.CORE_PATH_UNREACHABLE,
                primary_device_id=config.core_switch.id,
                group_id=None,
                severity="CRITICAL",
                summary="核心网络或监控路径不可达",
                details={"device_ids": [config.core_switch.id]},
            ))

        downstream = [device for device in config.devices if device.id != config.core_switch.id and not device.maintenance]
        offline_count = sum(states[item.id].status == DeviceStatus.OFFLINE for item in downstream)
        mass_failure = (
            not core_offline
            and len(downstream) >= 2
            and offline_count / len(downstream) >= config.probe.batch_failure_ratio
        )
        if mass_failure:
            decisions.append(IncidentDecision(
                key="mass-unreachable",
                incident_type=IncidentType.MASS_UNREACHABLE,
                primary_device_id=config.core_switch.id,
                group_id=None,
                severity="CRITICAL",
                summary="多设备批量不可达（{}/{}）".format(offline_count, len(downstream)),
                details={"offline_count": offline_count, "device_count": len(downstream)},
            ))

        suppression_key = "core-path" if core_offline else ("mass-unreachable" if mass_failure else None)
        for group in config.groups:
            if not group.enabled or group.maintenance:
                continue
            switch_offline = states[group.switch.id].status == DeviceStatus.OFFLINE
            terminal_offline = states[group.terminal.id].status == DeviceStatus.OFFLINE
            decision = None
            if switch_offline and terminal_offline:
                decision = IncidentDecision(
                    key="group:{}".format(group.id),
                    incident_type=IncidentType.GROUP_UNREACHABLE,
                    primary_device_id=group.switch.id,
                    group_id=group.id,
                    severity="CRITICAL",
                    summary="{}：汇聚交换机及下属终端不可达".format(group.name),
                    details={"device_ids": [group.switch.id, group.terminal.id]},
                    suppressed_by_key=suppression_key,
                )
            elif switch_offline:
                decision = IncidentDecision(
                    key="switch-management:{}".format(group.switch.id),
                    incident_type=IncidentType.SWITCH_MANAGEMENT_UNREACHABLE,
                    primary_device_id=group.switch.id,
                    group_id=group.id,
                    severity="WARNING",
                    summary="{}：交换机管理地址不可达，终端仍在线".format(group.name),
                    details={"device_ids": [group.switch.id]},
                    suppressed_by_key=suppression_key,
                )
            elif terminal_offline:
                decision = IncidentDecision(
                    key="terminal:{}".format(group.terminal.id),
                    incident_type=IncidentType.TERMINAL_UNREACHABLE,
                    primary_device_id=group.terminal.id,
                    group_id=group.id,
                    severity="WARNING",
                    summary="{}：会议终端离线".format(group.name),
                    details={"device_ids": [group.terminal.id], "parent_id": group.switch.id},
                    suppressed_by_key=suppression_key,
                )
            if decision:
                decisions.append(decision)
        return decisions
