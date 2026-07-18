import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

from app.models import (
    Incident,
    IncidentStatus,
    IncidentType,
    NotificationJob,
)
from app.notifications.email import EmailNotifier
from app.notifications.feishu import FeishuNotifier
from app.notifications.renderer import MessageRenderer
from conftest import make_config


def job():
    now = datetime.now(timezone.utc)
    incident = Incident(
        "INC-20260715-0001", "terminal:vc1",
        IncidentType.TERMINAL_UNREACHABLE, "WARNING", "g1", "vc1",
        IncidentStatus.OPEN, None, now, now, None, None, None,
        "一楼会议室：会议终端离线", {},
    )
    return NotificationJob(incident, "ALERT")


def test_renderer_contains_actionable_device_context(tmp_path):
    renderer = MessageRenderer(make_config(tmp_path))
    text = renderer.text(job())
    assert "一楼会议室" in text
    assert "一楼终端（192.168.1.20）" in text
    assert "一楼交换机（192.168.1.10）" in text
    assert "INC-20260715-0001" in text


def test_feishu_payload_and_signature(tmp_path, monkeypatch):
    config = make_config(tmp_path)
    renderer = MessageRenderer(config)
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def getcode(self):
            return 200

        def read(self):
            return b'{"code": 0, "msg": "ok"}'

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setenv("FEISHU_WEBHOOK", "https://example.invalid/hook")
    monkeypatch.setenv("FEISHU_SECRET", "test-secret")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    notifier = FeishuNotifier(config.notifications.feishu, renderer, 1)
    assert notifier._send_sync("测试") == 200
    payload = captured["payload"]
    key = "{}\ntest-secret".format(payload["timestamp"]).encode("utf-8")
    expected = base64.b64encode(
        hmac.new(key, digestmod=hashlib.sha256).digest()
    ).decode("ascii")
    assert payload["sign"] == expected
    assert payload["content"]["text"] == "测试"


def test_email_ssl_uses_login_and_utf8_message(tmp_path, monkeypatch):
    config = make_config(tmp_path)
    renderer = MessageRenderer(config)
    client = MagicMock()
    context_manager = MagicMock()
    context_manager.__enter__.return_value = client
    monkeypatch.setattr("smtplib.SMTP_SSL", MagicMock(return_value=context_manager))
    monkeypatch.setenv("SMTP_USERNAME", "user@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "test-password")
    notifier = EmailNotifier(config.notifications.email, renderer, 1)
    notifier._send_sync(job())
    client.login.assert_called_once_with("user@example.com", "test-password")
    message = client.send_message.call_args.args[0]
    assert "网络告警" in str(message["Subject"])
    assert "一楼终端" in message.get_content()
