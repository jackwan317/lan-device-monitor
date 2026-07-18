from datetime import datetime, timedelta, timezone

from app.models import IncidentDecision, IncidentStatus, IncidentType
from app.monitoring.incident_manager import IncidentManager
from app.storage.database import Database


def decision(key="terminal:vc1", suppressed_by_key=None):
    return IncidentDecision(
        key, IncidentType.TERMINAL_UNREACHABLE, "vc1", "g1", "WARNING",
        "一楼会议室：会议终端离线", {}, suppressed_by_key,
    )


def root_decision():
    return IncidentDecision(
        "core-path", IncidentType.CORE_PATH_UNREACHABLE, "core", None,
        "CRITICAL", "核心网络或监控路径不可达", {}, None,
    )


def test_deduplicates_and_recovers_only_after_sent_alert(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    manager = IncidentManager(database)
    now = datetime.now(timezone.utc)
    with database.transaction():
        first = manager.apply([decision()], now)
    assert len(first) == 1
    with database.transaction():
        second = manager.apply([decision()], now + timedelta(seconds=10))
    assert second == []

    with database.transaction():
        recovery_before_send = manager.apply([], now + timedelta(seconds=20))
    assert recovery_before_send == []
    assert database.list_incidents()[0].status == IncidentStatus.RESOLVED
    database.close()


def test_recovery_notification_after_successful_alert(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    manager = IncidentManager(database)
    now = datetime.now(timezone.utc)
    with database.transaction():
        jobs = manager.apply([decision()], now)
    database.mark_alert_sent(jobs[0].incident.incident_id)
    with database.transaction():
        recovery = manager.apply([], now + timedelta(minutes=2))
    assert len(recovery) == 1
    assert recovery[0].notification_type == "RECOVERY"
    assert recovery[0].incident.duration_seconds == 120
    database.close()


def test_suppressed_child_alerts_when_core_recovers(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    manager = IncidentManager(database)
    now = datetime.now(timezone.utc)
    with database.transaction():
        initial = manager.apply(
            [root_decision(), decision(suppressed_by_key="core-path")], now
        )
    assert len(initial) == 1
    active = database.active_incidents()
    assert active["terminal:vc1"]["status"] == "SUPPRESSED"

    with database.transaction():
        after_recovery = manager.apply([decision()], now + timedelta(minutes=1))
    assert len(after_recovery) == 1
    assert after_recovery[0].incident.incident_key == "terminal:vc1"
    database.close()


def test_restart_does_not_repeat_initial_alert(tmp_path):
    path = str(tmp_path / "test.db")
    now = datetime.now(timezone.utc)
    database = Database(path)
    with database.transaction():
        IncidentManager(database).apply([decision()], now)
    database.close()

    reopened = Database(path)
    with reopened.transaction():
        jobs = IncidentManager(reopened).apply([decision()], now + timedelta(seconds=10))
    assert jobs == []
    reopened.close()
