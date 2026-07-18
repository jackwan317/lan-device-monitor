from __future__ import annotations

import asyncio
import os
import smtplib
import ssl
from email.message import EmailMessage

from app.config import EmailConfig
from app.models import NotificationJob, NotificationResult
from app.notifications.base import Notifier
from app.notifications.renderer import MessageRenderer


class EmailNotifier(Notifier):
    channel = "email"

    def __init__(self, config: EmailConfig, renderer: MessageRenderer,
                 retry_count: int) -> None:
        self.config = config
        self.renderer = renderer
        self.retry_count = retry_count

    async def send(self, job: NotificationJob) -> NotificationResult:
        last_error = None
        for attempt in range(1, self.retry_count + 1):
            try:
                await asyncio.get_event_loop().run_in_executor(None, self._send_sync, job)
                return NotificationResult(self.channel, True, attempt, "SMTP_OK")
            except Exception as exc:
                last_error = str(exc)
                if attempt < self.retry_count:
                    await asyncio.sleep(2 ** (attempt - 1))
        return NotificationResult(self.channel, False, self.retry_count,
                                  error_message=last_error)

    def _send_sync(self, job: NotificationJob) -> None:
        message = EmailMessage()
        message["Subject"] = self.renderer.subject(job)
        message["From"] = self.config.from_address
        message["To"] = ", ".join(self.config.to_addresses)
        message.set_content(self.renderer.text(job), charset="utf-8")
        username = os.environ[self.config.username_env]
        password = os.environ[self.config.password_env]
        context = ssl.create_default_context()
        if self.config.security == "ssl":
            with smtplib.SMTP_SSL(
                self.config.host, self.config.port,
                timeout=self.config.timeout_seconds, context=context,
            ) as client:
                client.login(username, password)
                client.send_message(message)
            return
        with smtplib.SMTP(
            self.config.host, self.config.port, timeout=self.config.timeout_seconds
        ) as client:
            client.ehlo()
            if self.config.security == "starttls":
                client.starttls(context=context)
                client.ehlo()
            client.login(username, password)
            client.send_message(message)
