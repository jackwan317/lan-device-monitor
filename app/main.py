from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
from datetime import datetime
from typing import List, Optional

from app import __version__
from app.config import ConfigError, load_config, validate_secret_environment
from app.logging_config import configure_logging
from app.models import (
    Incident,
    IncidentStatus,
    IncidentType,
    NotificationJob,
)
from app.notifications.dispatcher import NotificationDispatcher
from app.notifications.email import EmailNotifier
from app.notifications.feishu import FeishuNotifier
from app.notifications.renderer import MessageRenderer
from app.probes.ping import SystemPingProbe
from app.scheduler import MonitorService
from app.storage.database import Database


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="局域网设备掉线监控")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "validate-config", "check-once", "status"):
        child = subparsers.add_parser(name)
        child.add_argument("--config", required=True)
        if name == "run":
            child.add_argument("--verbose", action="store_true")
    test = subparsers.add_parser("test-notification")
    test.add_argument("--config", required=True)
    test.add_argument("--channel", required=True, choices=("feishu", "email"))
    return parser


def _notifiers(config, database, selected: Optional[str] = None):
    renderer = MessageRenderer(config)
    channels = [selected] if selected else config.notifications.enabled_channels
    values = []
    if "feishu" in channels and config.notifications.feishu:
        values.append(FeishuNotifier(
            config.notifications.feishu, renderer, config.notifications.retry_count
        ))
    if "email" in channels and config.notifications.email:
        values.append(EmailNotifier(
            config.notifications.email, renderer, config.notifications.retry_count
        ))
    return values


async def _check_once(config) -> int:
    probe = SystemPingProbe(
        config.probe.packets_per_round, config.probe.timeout_seconds
    )
    print("{:<24} {:<16} {}".format("设备", "IP", "结果"))
    results = await asyncio.gather(*(probe.probe(device) for device in config.devices))
    for device, result in zip(config.devices, results):
        detail = "在线" if result.success else "不可达 ({})".format(result.error_type)
        print("{:<24} {:<16} {}".format(device.name, device.ip, detail))
    return 0 if all(item.success for item in results) else 2


async def _test_notification(config, channel: str) -> int:
    validate_secret_environment(config, channel)
    database = Database(config.storage.sqlite_path)
    try:
        dispatcher = NotificationDispatcher(_notifiers(config, database, channel), database)
        now = datetime.now().astimezone()
        incident = Incident(
            incident_id="TEST-{}".format(now.strftime("%Y%m%d%H%M%S")),
            incident_key="notification-test",
            incident_type=IncidentType.CORE_PATH_UNREACHABLE,
            severity="INFO",
            group_id=None,
            primary_device_id=config.core_switch.id,
            status=IncidentStatus.OPEN,
            suppressed_by_incident_id=None,
            opened_at=now,
            confirmed_at=now,
            resolved_at=None,
            duration_seconds=None,
            last_reminded_at=None,
            summary="通知渠道测试（并非真实故障）",
            details={},
        )
        results = await dispatcher.send(NotificationJob(incident, "ALERT"))
        return 0 if all(item.success for item in results) else 3
    finally:
        database.close()


async def _run(config, verbose: bool) -> int:
    validate_secret_environment(config)
    configure_logging(
        config.storage.log_path, config.storage.log_retention_days, verbose
    )
    logger = logging.getLogger(__name__)
    logger.info("程序启动 version=%s devices=%s", __version__, len(config.devices))
    database = Database(config.storage.sqlite_path)
    probe = SystemPingProbe(
        config.probe.packets_per_round, config.probe.timeout_seconds
    )
    dispatcher = NotificationDispatcher(_notifiers(config, database), database)
    service = MonitorService(config, database, probe, dispatcher)
    try:
        await service.run_forever()
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("程序停止")
        return 0
    finally:
        database.close()


def _status(config) -> int:
    database = Database(config.storage.sqlite_path)
    try:
        states = database.load_states()
        print("当前设备状态")
        for device in config.devices:
            state = states.get(device.id)
            print("- {} ({})：{}，最后检测 {}".format(
                device.name, device.ip,
                state.status.value if state else "UNKNOWN",
                state.last_check_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
                if state and state.last_check_at else "无",
            ))
        active = [item for item in database.list_incidents(100)
                  if item.status in (IncidentStatus.OPEN, IncidentStatus.SUPPRESSED)]
        print("未关闭事件：{} 个".format(len(active)))
        for incident in active:
            print("- {} {} {}".format(
                incident.incident_id, incident.status.value, incident.summary
            ))
        return 0
    finally:
        database.close()


def main(argv: Optional[List[str]] = None) -> int:
    args = _parser().parse_args(argv)
    try:
        config = load_config(args.config)
        if args.command == "validate-config":
            validate_secret_environment(config)
            print("配置有效：{} 台设备，{} 个监控组".format(
                len(config.devices), len(config.groups)
            ))
            return 0
        if args.command == "check-once":
            return asyncio.run(_check_once(config))
        if args.command == "test-notification":
            return asyncio.run(_test_notification(config, args.channel))
        if args.command == "status":
            return _status(config)
        return asyncio.run(_run(config, args.verbose))
    except ConfigError as exc:
        print("配置错误：{}".format(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        logging.exception("程序异常")
        print("程序异常：{}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
