from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional

from app.models import (
    DeviceRuntimeState,
    DeviceStatus,
    Incident,
    IncidentStatus,
    IncidentType,
    NotificationResult,
    ProbeResult,
)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _datetime(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


class Database:
    def __init__(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def close(self) -> None:
        self.connection.close()

    def _migrate(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS device_runtime_states (
                device_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                consecutive_successes INTEGER NOT NULL,
                consecutive_failures INTEGER NOT NULL,
                last_check_at TEXT,
                last_success_at TEXT,
                last_failure_at TEXT,
                last_latency_ms REAL,
                updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS probe_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                checked_at TEXT NOT NULL,
                success INTEGER NOT NULL,
                attempts INTEGER NOT NULL,
                successful_attempts INTEGER NOT NULL,
                packet_loss_percent REAL NOT NULL,
                average_latency_ms REAL,
                error_type TEXT,
                error_message TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_probe_device_time
                ON probe_history(device_id, checked_at);
            CREATE TABLE IF NOT EXISTS incidents (
                incident_id TEXT PRIMARY KEY,
                incident_key TEXT NOT NULL,
                incident_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                group_id TEXT,
                primary_device_id TEXT NOT NULL,
                status TEXT NOT NULL,
                suppressed_by_incident_id TEXT,
                opened_at TEXT NOT NULL,
                confirmed_at TEXT NOT NULL,
                resolved_at TEXT,
                duration_seconds INTEGER,
                last_reminded_at TEXT,
                summary TEXT NOT NULL,
                details_json TEXT NOT NULL,
                alert_attempted INTEGER NOT NULL DEFAULT 0,
                alert_sent INTEGER NOT NULL DEFAULT 0
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_incident_key
                ON incidents(incident_key)
                WHERE status IN ('OPEN', 'SUPPRESSED');
            CREATE INDEX IF NOT EXISTS idx_incidents_status_device
                ON incidents(status, primary_device_id);
            CREATE TABLE IF NOT EXISTS notification_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                notification_type TEXT NOT NULL,
                attempt INTEGER NOT NULL,
                status TEXT NOT NULL,
                sent_at TEXT NOT NULL,
                response_code TEXT,
                error_message TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_notifications_incident
                ON notification_logs(incident_id, channel);
            CREATE TABLE IF NOT EXISTS application_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        try:
            self.connection.execute("BEGIN IMMEDIATE")
            yield
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise

    def load_states(self) -> Dict[str, DeviceRuntimeState]:
        rows = self.connection.execute("SELECT * FROM device_runtime_states").fetchall()
        return {
            row["device_id"]: DeviceRuntimeState(
                device_id=row["device_id"],
                status=DeviceStatus(row["status"]),
                consecutive_successes=row["consecutive_successes"],
                consecutive_failures=row["consecutive_failures"],
                last_check_at=_datetime(row["last_check_at"]),
                last_success_at=_datetime(row["last_success_at"]),
                last_failure_at=_datetime(row["last_failure_at"]),
                last_latency_ms=row["last_latency_ms"],
                updated_at=_datetime(row["updated_at"]),
            )
            for row in rows
        }

    def save_state(self, state: DeviceRuntimeState) -> None:
        self.connection.execute(
            """INSERT INTO device_runtime_states VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(device_id) DO UPDATE SET
                 status=excluded.status,
                 consecutive_successes=excluded.consecutive_successes,
                 consecutive_failures=excluded.consecutive_failures,
                 last_check_at=excluded.last_check_at,
                 last_success_at=excluded.last_success_at,
                 last_failure_at=excluded.last_failure_at,
                 last_latency_ms=excluded.last_latency_ms,
                 updated_at=excluded.updated_at""",
            (
                state.device_id, state.status.value, state.consecutive_successes,
                state.consecutive_failures, _iso(state.last_check_at),
                _iso(state.last_success_at), _iso(state.last_failure_at),
                state.last_latency_ms, _iso(state.updated_at),
            ),
        )

    def save_probe(self, result: ProbeResult) -> None:
        self.connection.execute(
            """INSERT INTO probe_history
               (device_id, checked_at, success, attempts, successful_attempts,
                packet_loss_percent, average_latency_ms, error_type, error_message)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                result.device_id, _iso(result.checked_at), int(result.success),
                result.attempts, result.successful_attempts,
                result.packet_loss_percent, result.average_latency_ms,
                result.error_type, result.error_message,
            ),
        )

    def active_incidents(self) -> Dict[str, sqlite3.Row]:
        rows = self.connection.execute(
            "SELECT * FROM incidents WHERE status IN ('OPEN', 'SUPPRESSED')"
        ).fetchall()
        return {row["incident_key"]: row for row in rows}

    def next_incident_id(self, now: datetime) -> str:
        day = now.strftime("%Y%m%d")
        key = "incident-sequence:{}".format(day)
        row = self.connection.execute(
            "SELECT value FROM application_state WHERE key = ?", (key,)
        ).fetchone()
        sequence = int(row["value"]) + 1 if row else 1
        self.connection.execute(
            """INSERT INTO application_state(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
            (key, str(sequence)),
        )
        return "INC-{}-{:04d}".format(day, sequence)

    def incident_from_row(self, row: sqlite3.Row) -> Incident:
        return Incident(
            incident_id=row["incident_id"],
            incident_key=row["incident_key"],
            incident_type=IncidentType(row["incident_type"]),
            severity=row["severity"],
            group_id=row["group_id"],
            primary_device_id=row["primary_device_id"],
            status=IncidentStatus(row["status"]),
            suppressed_by_incident_id=row["suppressed_by_incident_id"],
            opened_at=_datetime(row["opened_at"]),
            confirmed_at=_datetime(row["confirmed_at"]),
            resolved_at=_datetime(row["resolved_at"]),
            duration_seconds=row["duration_seconds"],
            last_reminded_at=_datetime(row["last_reminded_at"]),
            summary=row["summary"],
            details=json.loads(row["details_json"]),
            alert_sent=bool(row["alert_sent"]),
        )

    def insert_incident(self, incident: Incident, alert_attempted: bool) -> None:
        self.connection.execute(
            """INSERT INTO incidents
               (incident_id, incident_key, incident_type, severity, group_id,
                primary_device_id, status, suppressed_by_incident_id, opened_at,
                confirmed_at, resolved_at, duration_seconds, last_reminded_at,
                summary, details_json, alert_attempted, alert_sent)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                incident.incident_id, incident.incident_key, incident.incident_type.value,
                incident.severity, incident.group_id, incident.primary_device_id,
                incident.status.value, incident.suppressed_by_incident_id,
                _iso(incident.opened_at), _iso(incident.confirmed_at),
                _iso(incident.resolved_at), incident.duration_seconds,
                _iso(incident.last_reminded_at), incident.summary,
                json.dumps(incident.details, ensure_ascii=False), int(alert_attempted),
                int(incident.alert_sent),
            ),
        )

    def update_active_incident(self, incident_id: str, status: IncidentStatus,
                               suppressed_by: Optional[str], summary: str,
                               details: dict, alert_attempted: Optional[bool] = None,
                               last_reminded_at: Optional[datetime] = None) -> None:
        sets = ["status=?", "suppressed_by_incident_id=?", "summary=?", "details_json=?"]
        values = [status.value, suppressed_by, summary,
                  json.dumps(details, ensure_ascii=False)]
        if alert_attempted is not None:
            sets.append("alert_attempted=?")
            values.append(int(alert_attempted))
        if last_reminded_at is not None:
            sets.append("last_reminded_at=?")
            values.append(_iso(last_reminded_at))
        values.append(incident_id)
        self.connection.execute(
            "UPDATE incidents SET {} WHERE incident_id=?".format(", ".join(sets)), values
        )

    def resolve_incident(self, incident_id: str, resolved_at: datetime) -> Incident:
        row = self.connection.execute(
            "SELECT * FROM incidents WHERE incident_id=?", (incident_id,)
        ).fetchone()
        opened_at = _datetime(row["opened_at"])
        duration = max(0, int((resolved_at - opened_at).total_seconds()))
        self.connection.execute(
            """UPDATE incidents SET status='RESOLVED', resolved_at=?,
               duration_seconds=?, suppressed_by_incident_id=NULL WHERE incident_id=?""",
            (_iso(resolved_at), duration, incident_id),
        )
        updated = self.connection.execute(
            "SELECT * FROM incidents WHERE incident_id=?", (incident_id,)
        ).fetchone()
        return self.incident_from_row(updated)

    def mark_alert_sent(self, incident_id: str) -> None:
        self.connection.execute(
            "UPDATE incidents SET alert_sent=1 WHERE incident_id=?", (incident_id,)
        )
        self.connection.commit()

    def log_notification(self, incident_id: str, notification_type: str,
                         result: NotificationResult, sent_at: datetime) -> None:
        self.connection.execute(
            """INSERT INTO notification_logs
               (incident_id, channel, notification_type, attempt, status,
                sent_at, response_code, error_message)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                incident_id, result.channel, notification_type, result.attempts,
                "SENT" if result.success else "FAILED", _iso(sent_at),
                result.response_code, result.error_message,
            ),
        )
        self.connection.commit()

    def list_incidents(self, limit: int = 20) -> List[Incident]:
        rows = self.connection.execute(
            "SELECT * FROM incidents ORDER BY opened_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self.incident_from_row(row) for row in rows]

    def cleanup(self, probe_days: int, incident_days: int) -> None:
        self.connection.execute(
            "DELETE FROM probe_history WHERE checked_at < datetime('now', ?)",
            ("-{} days".format(probe_days),),
        )
        self.connection.execute(
            """DELETE FROM incidents WHERE status='RESOLVED'
               AND resolved_at < datetime('now', ?)""",
            ("-{} days".format(incident_days),),
        )
        self.connection.commit()
