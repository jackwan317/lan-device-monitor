from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request

from app.config import FeishuConfig
from app.models import NotificationJob, NotificationResult
from app.notifications.base import Notifier
from app.notifications.renderer import MessageRenderer


class FeishuNotifier(Notifier):
    channel = "feishu"

    def __init__(self, config: FeishuConfig, renderer: MessageRenderer,
                 retry_count: int) -> None:
        self.config = config
        self.renderer = renderer
        self.retry_count = retry_count

    async def send(self, job: NotificationJob) -> NotificationResult:
        last_error = None
        last_code = None
        for attempt in range(1, self.retry_count + 1):
            try:
                last_code = await asyncio.get_event_loop().run_in_executor(
                    None, self._send_sync, self.renderer.text(job)
                )
                return NotificationResult(self.channel, True, attempt, str(last_code))
            except Exception as exc:
                last_error = str(exc)
                if attempt < self.retry_count:
                    await asyncio.sleep(2 ** (attempt - 1))
        return NotificationResult(self.channel, False, self.retry_count,
                                  str(last_code) if last_code else None, last_error)

    def _send_sync(self, text: str) -> int:
        webhook = os.environ[self.config.webhook_env]
        timestamp = str(int(time.time()))
        payload = {
            "timestamp": timestamp,
            "msg_type": "text",
            "content": {"text": text},
        }
        if self.config.secret_env:
            secret = os.environ[self.config.secret_env]
            signing_key = "{}\n{}".format(timestamp, secret).encode("utf-8")
            digest = hmac.new(signing_key, digestmod=hashlib.sha256).digest()
            payload["sign"] = base64.b64encode(digest).decode("ascii")
        request = urllib.request.Request(
            webhook,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                status = response.getcode()
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError("飞书 HTTP {}".format(exc.code))
        business_code = body.get("code", body.get("StatusCode", 0))
        if status != 200 or business_code != 0:
            raise RuntimeError("飞书返回失败: HTTP {}, code {}, msg {}".format(
                status, business_code, body.get("msg", body.get("StatusMessage", ""))
            ))
        return status
