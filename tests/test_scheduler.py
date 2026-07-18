from datetime import datetime, timezone

import pytest

from app.models import NotificationResult, ProbeResult
from app.probes.base import PingProbe
from app.scheduler import MonitorService
from app.storage.database import Database
from conftest import make_config


class FakeProbe(PingProbe):
    def __init__(self, outcomes):
        self.outcomes = outcomes

    async def probe(self, device):
        value = self.outcomes.get(device.id, True)
        if isinstance(value, str):
            return ProbeResult(
                device.id, datetime.now(timezone.utc), False, 2, 0, 100,
                error_type=value, error_message="fake environment error",
            )
        return ProbeResult(
            device.id, datetime.now(timezone.utc), value, 2,
            2 if value else 0, 0 if value else 100,
            error_type=None if value else "TIMEOUT",
        )


class FakeDispatcher:
    def __init__(self):
        self.jobs = []

    async def send(self, job):
        self.jobs.append(job)
        return [NotificationResult("fake", True, 1)]


@pytest.mark.asyncio
async def test_monitor_round_creates_alert_at_threshold(tmp_path):
    config = make_config(tmp_path)
    database = Database(config.storage.sqlite_path)
    dispatcher = FakeDispatcher()
    service = MonitorService(
        config, database, FakeProbe({"vc1": False}), dispatcher
    )
    await service.run_round()
    await service.run_round()
    assert dispatcher.jobs == []
    await service.run_round()
    assert len(dispatcher.jobs) == 1
    assert dispatcher.jobs[0].incident.incident_key == "terminal:vc1"
    database.close()


@pytest.mark.asyncio
async def test_core_probe_environment_error_pauses_incident_changes(tmp_path):
    config = make_config(tmp_path, failure_threshold=1)
    database = Database(config.storage.sqlite_path)
    dispatcher = FakeDispatcher()
    service = MonitorService(
        config, database, FakeProbe({"vc1": False}), dispatcher
    )
    await service.run_round()
    assert len(dispatcher.jobs) == 1

    service.probe = FakeProbe({"core": "PROBE_INTERNAL_ERROR"})
    await service.run_round()
    assert len(dispatcher.jobs) == 1
    assert "terminal:vc1" in database.active_incidents()
    database.close()
