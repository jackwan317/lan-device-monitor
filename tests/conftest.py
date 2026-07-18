from app.config import (
    AppConfig,
    EmailConfig,
    FeishuConfig,
    NotificationConfig,
    ProbeConfig,
    StorageConfig,
)
from app.models import Device, DeviceType, MonitoringGroup


def make_config(tmp_path, failure_threshold=3, recovery_threshold=2,
                batch_failure_ratio=0.8):
    core = Device("core", "核心交换机", "192.168.1.1", DeviceType.CORE_SWITCH)
    switch1 = Device(
        "sw1", "一楼交换机", "192.168.1.10", DeviceType.SWITCH,
        "g1", "一楼会议室",
    )
    terminal1 = Device(
        "vc1", "一楼终端", "192.168.1.20", DeviceType.TERMINAL,
        "g1", "一楼会议室", "sw1",
    )
    switch2 = Device(
        "sw2", "二楼交换机", "192.168.1.11", DeviceType.SWITCH,
        "g2", "二楼会议室",
    )
    terminal2 = Device(
        "vc2", "二楼终端", "192.168.1.21", DeviceType.TERMINAL,
        "g2", "二楼会议室", "sw2",
    )
    notifications = NotificationConfig(
        ["feishu", "email"], True, 0, 3,
        FeishuConfig("FEISHU_WEBHOOK", "FEISHU_SECRET"),
        EmailConfig(
            "smtp.example.com", 465, "ssl", "SMTP_USERNAME",
            "SMTP_PASSWORD", "from@example.com", ["to@example.com"],
        ),
    )
    return AppConfig(
        "test", "Asia/Shanghai", "test-host",
        ProbeConfig(
            interval_seconds=10,
            packets_per_round=2,
            timeout_seconds=1.5,
            failure_threshold=failure_threshold,
            recovery_threshold=recovery_threshold,
            max_concurrency=10,
            startup_grace_seconds=0,
            batch_failure_ratio=batch_failure_ratio,
        ),
        core,
        [
            MonitoringGroup("g1", "一楼会议室", switch1, terminal1),
            MonitoringGroup("g2", "二楼会议室", switch2, terminal2),
        ],
        notifications,
        StorageConfig(str(tmp_path / "monitor.db"), str(tmp_path / "monitor.log"), 30, 365),
    )
