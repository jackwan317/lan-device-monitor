from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from app.models import Device, DeviceType, MonitoringGroup


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ProbeConfig:
    interval_seconds: float = 10
    packets_per_round: int = 2
    timeout_seconds: float = 1.5
    failure_threshold: int = 3
    recovery_threshold: int = 2
    max_concurrency: int = 50
    startup_grace_seconds: float = 30
    batch_failure_ratio: float = 0.8


@dataclass(frozen=True)
class FeishuConfig:
    webhook_env: str
    secret_env: Optional[str]
    timeout_seconds: float = 5


@dataclass(frozen=True)
class EmailConfig:
    host: str
    port: int
    security: str
    username_env: str
    password_env: str
    from_address: str
    to_addresses: List[str]
    timeout_seconds: float = 10


@dataclass(frozen=True)
class NotificationConfig:
    enabled_channels: List[str]
    notify_on_recovery: bool
    repeat_interval_minutes: int
    retry_count: int
    feishu: Optional[FeishuConfig]
    email: Optional[EmailConfig]


@dataclass(frozen=True)
class StorageConfig:
    sqlite_path: str
    log_path: str
    log_retention_days: int
    incident_retention_days: int


@dataclass(frozen=True)
class AppConfig:
    name: str
    timezone: str
    monitor_host_name: str
    probe: ProbeConfig
    core_switch: Device
    groups: List[MonitoringGroup]
    notifications: NotificationConfig
    storage: StorageConfig

    @property
    def devices(self) -> List[Device]:
        devices = [self.core_switch]
        for group in self.groups:
            if group.enabled:
                devices.extend((group.switch, group.terminal))
        return devices


def _required(mapping: Dict[str, Any], key: str, path: str) -> Any:
    value = mapping.get(key)
    if value is None or value == "":
        raise ConfigError("缺少配置字段: {}.{}".format(path, key))
    return value


def _positive(value: Any, path: str, integer: bool = False) -> Any:
    try:
        parsed = int(value) if integer else float(value)
    except (TypeError, ValueError):
        raise ConfigError("{} 必须是正数".format(path))
    if parsed <= 0:
        raise ConfigError("{} 必须是正数".format(path))
    return parsed


def _device(raw: Dict[str, Any], device_type: DeviceType, path: str,
            group_id: Optional[str] = None, group_name: Optional[str] = None,
            parent_id: Optional[str] = None, maintenance: bool = False) -> Device:
    device_id = str(_required(raw, "id", path))
    ip = str(_required(raw, "ip", path))
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        raise ConfigError("{}.ip 不是合法 IP 地址: {}".format(path, ip))
    return Device(
        id=device_id,
        name=str(_required(raw, "name", path)),
        ip=ip,
        type=device_type,
        group_id=group_id,
        group_name=group_name,
        parent_id=parent_id,
        maintenance=maintenance,
    )


def load_config(path: str, require_secrets: bool = False) -> AppConfig:
    config_path = Path(path)
    if not config_path.is_file():
        raise ConfigError("配置文件不存在: {}".format(path))
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError("YAML 格式错误: {}".format(exc))
    if not isinstance(raw, dict):
        raise ConfigError("配置文件根节点必须是对象")

    app_raw = raw.get("app", {})
    probe_raw = raw.get("probe", {})
    probe = ProbeConfig(
        interval_seconds=_positive(probe_raw.get("interval_seconds", 10), "probe.interval_seconds"),
        packets_per_round=_positive(probe_raw.get("packets_per_round", 2), "probe.packets_per_round", True),
        timeout_seconds=_positive(probe_raw.get("timeout_seconds", 1.5), "probe.timeout_seconds"),
        failure_threshold=_positive(probe_raw.get("failure_threshold", 3), "probe.failure_threshold", True),
        recovery_threshold=_positive(probe_raw.get("recovery_threshold", 2), "probe.recovery_threshold", True),
        max_concurrency=_positive(probe_raw.get("max_concurrency", 50), "probe.max_concurrency", True),
        startup_grace_seconds=float(probe_raw.get("startup_grace_seconds", 30)),
        batch_failure_ratio=float(probe_raw.get("batch_failure_ratio", 0.8)),
    )
    if probe.startup_grace_seconds < 0:
        raise ConfigError("probe.startup_grace_seconds 不能为负数")
    if not 0 < probe.batch_failure_ratio <= 1:
        raise ConfigError("probe.batch_failure_ratio 必须大于 0 且不大于 1")

    reference = raw.get("reference", {})
    core = _device(_required(reference, "core_switch", "reference"), DeviceType.CORE_SWITCH,
                   "reference.core_switch")
    groups: List[MonitoringGroup] = []
    group_ids = set()
    for index, group_raw in enumerate(raw.get("groups", [])):
        path_prefix = "groups[{}]".format(index)
        group_id = str(_required(group_raw, "id", path_prefix))
        if group_id in group_ids:
            raise ConfigError("监控组 ID 重复: {}".format(group_id))
        group_ids.add(group_id)
        group_name = str(_required(group_raw, "name", path_prefix))
        maintenance = bool(group_raw.get("maintenance", False))
        switch = _device(_required(group_raw, "switch", path_prefix), DeviceType.SWITCH,
                         path_prefix + ".switch", group_id, group_name,
                         maintenance=maintenance)
        terminal = _device(_required(group_raw, "terminal", path_prefix), DeviceType.TERMINAL,
                           path_prefix + ".terminal", group_id, group_name, switch.id,
                           maintenance)
        groups.append(MonitoringGroup(group_id, group_name, switch, terminal,
                                      bool(group_raw.get("enabled", True)), maintenance))
    if not groups:
        raise ConfigError("至少需要配置一个监控组")

    notifications_raw = raw.get("notifications", {})
    channels = list(notifications_raw.get("enabled_channels", []))
    if not channels or any(channel not in ("feishu", "email") for channel in channels):
        raise ConfigError("notifications.enabled_channels 至少包含 feishu 或 email")
    feishu_raw = notifications_raw.get("feishu")
    feishu = None
    if feishu_raw:
        feishu = FeishuConfig(
            webhook_env=str(_required(feishu_raw, "webhook_env", "notifications.feishu")),
            secret_env=str(feishu_raw["secret_env"]) if feishu_raw.get("secret_env") else None,
            timeout_seconds=_positive(feishu_raw.get("timeout_seconds", 5),
                                      "notifications.feishu.timeout_seconds"),
        )
    email_raw = notifications_raw.get("email")
    email = None
    if email_raw:
        security = str(email_raw.get("security", "ssl")).lower()
        if security not in ("ssl", "starttls", "none"):
            raise ConfigError("notifications.email.security 只允许 ssl、starttls、none")
        recipients = list(email_raw.get("to_addresses", []))
        if not recipients:
            raise ConfigError("notifications.email.to_addresses 不能为空")
        email = EmailConfig(
            host=str(_required(email_raw, "host", "notifications.email")),
            port=_positive(email_raw.get("port", 465), "notifications.email.port", True),
            security=security,
            username_env=str(_required(email_raw, "username_env", "notifications.email")),
            password_env=str(_required(email_raw, "password_env", "notifications.email")),
            from_address=str(_required(email_raw, "from_address", "notifications.email")),
            to_addresses=[str(item) for item in recipients],
            timeout_seconds=_positive(email_raw.get("timeout_seconds", 10),
                                      "notifications.email.timeout_seconds"),
        )
    if "feishu" in channels and not feishu:
        raise ConfigError("启用 feishu 时必须配置 notifications.feishu")
    if "email" in channels and not email:
        raise ConfigError("启用 email 时必须配置 notifications.email")

    notification_config = NotificationConfig(
        enabled_channels=channels,
        notify_on_recovery=bool(notifications_raw.get("notify_on_recovery", True)),
        repeat_interval_minutes=int(notifications_raw.get("repeat_interval_minutes", 0)),
        retry_count=_positive(notifications_raw.get("retry_count", 3),
                              "notifications.retry_count", True),
        feishu=feishu,
        email=email,
    )
    storage_raw = raw.get("storage", {})
    storage = StorageConfig(
        sqlite_path=str(storage_raw.get("sqlite_path", "./data/monitor.db")),
        log_path=str(storage_raw.get("log_path", "./logs/monitor.log")),
        log_retention_days=_positive(storage_raw.get("log_retention_days", 30),
                                     "storage.log_retention_days", True),
        incident_retention_days=_positive(storage_raw.get("incident_retention_days", 365),
                                          "storage.incident_retention_days", True),
    )
    result = AppConfig(
        name=str(app_raw.get("name", "lan-device-monitor")),
        timezone=str(app_raw.get("timezone", "Asia/Shanghai")),
        monitor_host_name=str(app_raw.get("monitor_host_name", os.environ.get("COMPUTERNAME", "monitor-pc"))),
        probe=probe,
        core_switch=core,
        groups=groups,
        notifications=notification_config,
        storage=storage,
    )
    _validate_unique_devices(result.devices)
    if require_secrets:
        validate_secret_environment(result)
    return result


def _validate_unique_devices(devices: List[Device]) -> None:
    ids = set()
    ips = set()
    for device in devices:
        if device.id in ids:
            raise ConfigError("设备 ID 重复: {}".format(device.id))
        if device.ip in ips:
            raise ConfigError("设备 IP 重复: {}".format(device.ip))
        ids.add(device.id)
        ips.add(device.ip)


def validate_secret_environment(config: AppConfig, channel: Optional[str] = None) -> None:
    channels = [channel] if channel else config.notifications.enabled_channels
    missing = []
    if "feishu" in channels and config.notifications.feishu:
        env_names = [config.notifications.feishu.webhook_env]
        if config.notifications.feishu.secret_env:
            env_names.append(config.notifications.feishu.secret_env)
        missing.extend(name for name in env_names if not os.environ.get(name))
    if "email" in channels and config.notifications.email:
        env_names = [config.notifications.email.username_env, config.notifications.email.password_env]
        missing.extend(name for name in env_names if not os.environ.get(name))
    if missing:
        raise ConfigError("缺少环境变量: {}".format(", ".join(sorted(set(missing)))))
