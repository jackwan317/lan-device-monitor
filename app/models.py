from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class DeviceType(str, Enum):
    CORE_SWITCH = "core_switch"
    SWITCH = "switch"
    TERMINAL = "terminal"


class DeviceStatus(str, Enum):
    UNKNOWN = "UNKNOWN"
    ONLINE = "ONLINE"
    SUSPECT_OFFLINE = "SUSPECT_OFFLINE"
    OFFLINE = "OFFLINE"
    RECOVERING = "RECOVERING"
    MAINTENANCE = "MAINTENANCE"


class IncidentStatus(str, Enum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    SUPPRESSED = "SUPPRESSED"


class IncidentType(str, Enum):
    CORE_PATH_UNREACHABLE = "CORE_PATH_UNREACHABLE"
    GROUP_UNREACHABLE = "GROUP_UNREACHABLE"
    SWITCH_MANAGEMENT_UNREACHABLE = "SWITCH_MANAGEMENT_UNREACHABLE"
    TERMINAL_UNREACHABLE = "TERMINAL_UNREACHABLE"
    MASS_UNREACHABLE = "MASS_UNREACHABLE"


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    ip: str
    type: DeviceType
    group_id: Optional[str] = None
    group_name: Optional[str] = None
    parent_id: Optional[str] = None
    maintenance: bool = False


@dataclass(frozen=True)
class ProbeResult:
    device_id: str
    checked_at: datetime
    success: bool
    attempts: int
    successful_attempts: int
    packet_loss_percent: float
    average_latency_ms: Optional[float] = None
    error_type: Optional[str] = None
    error_message: Optional[str] = None


@dataclass
class DeviceRuntimeState:
    device_id: str
    status: DeviceStatus = DeviceStatus.UNKNOWN
    consecutive_successes: int = 0
    consecutive_failures: int = 0
    last_check_at: Optional[datetime] = None
    last_success_at: Optional[datetime] = None
    last_failure_at: Optional[datetime] = None
    last_latency_ms: Optional[float] = None
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class StateTransition:
    device_id: str
    previous_status: DeviceStatus
    current_status: DeviceStatus
    changed: bool


@dataclass(frozen=True)
class IncidentDecision:
    key: str
    incident_type: IncidentType
    primary_device_id: str
    group_id: Optional[str]
    severity: str
    summary: str
    details: Dict[str, Any] = field(default_factory=dict)
    suppressed_by_key: Optional[str] = None


@dataclass
class Incident:
    incident_id: str
    incident_key: str
    incident_type: IncidentType
    severity: str
    group_id: Optional[str]
    primary_device_id: str
    status: IncidentStatus
    suppressed_by_incident_id: Optional[str]
    opened_at: datetime
    confirmed_at: datetime
    resolved_at: Optional[datetime]
    duration_seconds: Optional[int]
    last_reminded_at: Optional[datetime]
    summary: str
    details: Dict[str, Any]
    alert_sent: bool = False


@dataclass(frozen=True)
class NotificationJob:
    incident: Incident
    notification_type: str


@dataclass(frozen=True)
class NotificationResult:
    channel: str
    success: bool
    attempts: int
    response_code: Optional[str] = None
    error_message: Optional[str] = None


@dataclass(frozen=True)
class MonitoringGroup:
    id: str
    name: str
    switch: Device
    terminal: Device
    enabled: bool = True
    maintenance: bool = False


@dataclass(frozen=True)
class RoundOutcome:
    checked_at: datetime
    states: Dict[str, DeviceRuntimeState]
    decisions: List[IncidentDecision]
    notification_jobs: List[NotificationJob]
