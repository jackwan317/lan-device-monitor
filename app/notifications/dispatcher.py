from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Iterable, List

from app.models import NotificationJob, NotificationResult
from app.notifications.base import Notifier
from app.storage.database import Database


class NotificationDispatcher:
    def __init__(self, notifiers: Iterable[Notifier], database: Database) -> None:
        self.notifiers = list(notifiers)
        self.database = database
        self.logger = logging.getLogger(__name__)

    async def send(self, job: NotificationJob) -> List[NotificationResult]:
        raw_results = await asyncio.gather(
            *(notifier.send(job) for notifier in self.notifiers),
            return_exceptions=True,
        )
        results = []
        for index, value in enumerate(raw_results):
            if isinstance(value, Exception):
                result = NotificationResult(
                    self.notifiers[index].channel, False, 1, error_message=str(value)
                )
            else:
                result = value
            results.append(result)
            self.database.log_notification(
                job.incident.incident_id, job.notification_type, result,
                datetime.now().astimezone(),
            )
            log = self.logger.info if result.success else self.logger.error
            log("通知 %s %s: incident=%s channel=%s error=%s",
                job.notification_type, "成功" if result.success else "失败",
                job.incident.incident_id, result.channel, result.error_message)
        if job.notification_type == "ALERT" and any(item.success for item in results):
            self.database.mark_alert_sent(job.incident.incident_id)
        return results
