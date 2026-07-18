from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import NotificationJob, NotificationResult


class Notifier(ABC):
    channel: str

    @abstractmethod
    async def send(self, job: NotificationJob) -> NotificationResult:
        raise NotImplementedError
