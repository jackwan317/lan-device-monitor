from datetime import datetime, timezone

import pytest

from app.models import (
    Incident,
    IncidentStatus,
    IncidentType,
    NotificationJob,
    NotificationResult,
)
from app.notifications.base import Notifier
from app.notifications.dispatcher import NotificationDispatcher
from app.storage.database import Database


class FakeNotifier(Notifier):
    def __init__(self, channel, succeeds):
        self.channel = channel
        self.succeeds = succeeds

    async def send(self, job):
        return NotificationResult(
            self.channel, self.succeeds, 1,
            error_message=None if self.succeeds else "fake failure",
        )


def incident():
    now = datetime.now(timezone.utc)
    return Incident(
        "INC-1", "terminal:vc1", IncidentType.TERMINAL_UNREACHABLE,
        "WARNING", "g1", "vc1", IncidentStatus.OPEN, None, now, now,
        None, None, None, "终端离线", {},
    )


@pytest.mark.asyncio
async def test_channels_are_independent(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    dispatcher = NotificationDispatcher(
        [FakeNotifier("feishu", False), FakeNotifier("email", True)], database
    )
    results = await dispatcher.send(NotificationJob(incident(), "ALERT"))
    assert [item.success for item in results] == [False, True]
    database.close()
