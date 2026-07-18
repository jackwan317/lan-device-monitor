from __future__ import annotations

from datetime import datetime
from typing import Dict

from app.config import AppConfig
from app.models import Device, NotificationJob


class MessageRenderer:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.devices: Dict[str, Device] = {item.id: item for item in config.devices}

    def subject(self, job: NotificationJob) -> str:
        incident = job.incident
        device = self.devices.get(incident.primary_device_id)
        location = device.group_name if device and device.group_name else "核心网络"
        name = device.name if device else incident.primary_device_id
        if job.notification_type == "RECOVERY":
            return "[网络恢复] {} - {}".format(location, name)
        if job.notification_type == "REMINDER":
            return "[网络告警][持续] {} - {}".format(location, name)
        return "[网络告警][掉线] {} - {}".format(location, name)

    def text(self, job: NotificationJob) -> str:
        incident = job.incident
        device = self.devices.get(incident.primary_device_id)
        label = {
            "ALERT": "【网络告警】",
            "RECOVERY": "【网络恢复】",
            "REMINDER": "【网络告警：持续未恢复】",
        }[job.notification_type]
        lines = [
            label,
            "事件编号：{}".format(incident.incident_id),
            "事件类型：{}".format(incident.incident_type.value),
            "状态：{}".format(incident.summary),
        ]
        if device:
            if device.group_name:
                lines.append("位置：{}".format(device.group_name))
            lines.extend((
                "设备：{}（{}）".format(device.name, device.ip),
                "设备类型：{}".format(device.type.value),
            ))
            if device.parent_id and device.parent_id in self.devices:
                parent = self.devices[device.parent_id]
                lines.append("上级交换机：{}（{}）".format(parent.name, parent.ip))
        lines.append("监控主机：{}".format(self.config.monitor_host_name))
        lines.append("确认时间：{}".format(self._time(incident.confirmed_at)))
        if job.notification_type == "RECOVERY" and incident.resolved_at:
            lines.append("恢复时间：{}".format(self._time(incident.resolved_at)))
            lines.append("故障持续：{}".format(self._duration(incident.duration_seconds or 0)))
        return "\n".join(lines)

    @staticmethod
    def _time(value: datetime) -> str:
        return value.astimezone().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _duration(seconds: int) -> str:
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        parts = []
        if hours:
            parts.append("{} 小时".format(hours))
        if minutes:
            parts.append("{} 分".format(minutes))
        parts.append("{} 秒".format(seconds))
        return " ".join(parts)
