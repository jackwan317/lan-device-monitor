from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List

from app.models import (
    Incident,
    IncidentDecision,
    IncidentStatus,
    NotificationJob,
)
from app.storage.database import Database


class IncidentManager:
    def __init__(self, database: Database, repeat_interval_minutes: int = 0,
                 notify_on_recovery: bool = True) -> None:
        self.database = database
        self.repeat_interval_minutes = repeat_interval_minutes
        self.notify_on_recovery = notify_on_recovery

    def apply(self, decisions: List[IncidentDecision], now: datetime) -> List[NotificationJob]:
        jobs: List[NotificationJob] = []
        active = self.database.active_incidents()
        desired: Dict[str, IncidentDecision] = {item.key: item for item in decisions}

        for key, row in list(active.items()):
            if key not in desired:
                resolved = self.database.resolve_incident(row["incident_id"], now)
                if self.notify_on_recovery and resolved.alert_sent:
                    jobs.append(NotificationJob(resolved, "RECOVERY"))

        active = self.database.active_incidents()
        incident_ids = {key: row["incident_id"] for key, row in active.items()}
        ordered = sorted(decisions, key=lambda item: item.suppressed_by_key is not None)
        for decision in ordered:
            row = active.get(decision.key)
            suppressed_by_id = incident_ids.get(decision.suppressed_by_key) if decision.suppressed_by_key else None
            desired_status = IncidentStatus.SUPPRESSED if suppressed_by_id else IncidentStatus.OPEN
            if row:
                was_suppressed = row["status"] == IncidentStatus.SUPPRESSED.value
                should_alert = desired_status == IncidentStatus.OPEN and (
                    was_suppressed or not bool(row["alert_attempted"])
                )
                reminder_due = self._reminder_due(row, now) and desired_status == IncidentStatus.OPEN
                self.database.update_active_incident(
                    row["incident_id"], desired_status, suppressed_by_id,
                    decision.summary, decision.details,
                    alert_attempted=True if should_alert else None,
                    last_reminded_at=now if reminder_due else None,
                )
                refreshed = self.database.connection.execute(
                    "SELECT * FROM incidents WHERE incident_id=?", (row["incident_id"],)
                ).fetchone()
                incident = self.database.incident_from_row(refreshed)
                if should_alert:
                    jobs.append(NotificationJob(incident, "ALERT"))
                elif reminder_due:
                    jobs.append(NotificationJob(incident, "REMINDER"))
                continue

            incident_id = self.database.next_incident_id(now)
            incident = Incident(
                incident_id=incident_id,
                incident_key=decision.key,
                incident_type=decision.incident_type,
                severity=decision.severity,
                group_id=decision.group_id,
                primary_device_id=decision.primary_device_id,
                status=desired_status,
                suppressed_by_incident_id=suppressed_by_id,
                opened_at=now,
                confirmed_at=now,
                resolved_at=None,
                duration_seconds=None,
                last_reminded_at=None,
                summary=decision.summary,
                details=decision.details,
            )
            should_alert = desired_status == IncidentStatus.OPEN
            self.database.insert_incident(incident, alert_attempted=should_alert)
            incident_ids[decision.key] = incident_id
            active[decision.key] = self.database.connection.execute(
                "SELECT * FROM incidents WHERE incident_id=?", (incident_id,)
            ).fetchone()
            if should_alert:
                jobs.append(NotificationJob(incident, "ALERT"))
        return jobs

    def _reminder_due(self, row, now: datetime) -> bool:
        if self.repeat_interval_minutes <= 0 or not bool(row["alert_sent"]):
            return False
        basis_value = row["last_reminded_at"] or row["confirmed_at"]
        basis = datetime.fromisoformat(basis_value)
        return now - basis >= timedelta(minutes=self.repeat_interval_minutes)
