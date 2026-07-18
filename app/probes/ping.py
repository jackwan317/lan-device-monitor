from __future__ import annotations

import asyncio
import platform
import re
from datetime import datetime
from typing import List

from app.models import Device, ProbeResult
from app.probes.base import PingProbe


class SystemPingProbe(PingProbe):
    """Use the operating system ping command; no raw-socket privilege required."""

    def __init__(self, packets_per_round: int, timeout_seconds: float) -> None:
        self.packets_per_round = packets_per_round
        self.timeout_seconds = timeout_seconds

    def _command(self, ip: str) -> List[str]:
        if platform.system().lower() == "windows":
            return [
                "ping", "-n", str(self.packets_per_round),
                "-w", str(max(1, int(self.timeout_seconds * 1000))), ip,
            ]
        return [
            "ping", "-c", str(self.packets_per_round),
            "-W", str(max(1, int(self.timeout_seconds))), ip,
        ]

    async def probe(self, device: Device) -> ProbeResult:
        checked_at = datetime.now().astimezone()
        command = self._command(device.ip)
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            overall_timeout = self.packets_per_round * self.timeout_seconds + 5
            stdout, stderr = await asyncio.wait_for(process.communicate(), overall_timeout)
        except asyncio.TimeoutError:
            try:
                process.kill()
            except (NameError, ProcessLookupError):
                pass
            return self._failure(device.id, checked_at, "TIMEOUT", "ping 进程超时")
        except PermissionError as exc:
            return self._failure(device.id, checked_at, "PERMISSION_ERROR", str(exc))
        except FileNotFoundError:
            return self._failure(device.id, checked_at, "PROBE_INTERNAL_ERROR", "找不到系统 ping 命令")
        except OSError as exc:
            return self._failure(device.id, checked_at, "LOCAL_NETWORK_ERROR", str(exc))

        output = self._decode(stdout + b"\n" + stderr)
        success = process.returncode == 0
        successful_attempts = self.packets_per_round if success else 0
        packet_loss = 0.0 if success else 100.0
        loss_match = re.search(r"\((\d+(?:\.\d+)?)%\s*(?:loss|丢失)", output, re.IGNORECASE)
        if loss_match:
            packet_loss = float(loss_match.group(1))
            successful_attempts = max(
                0, round(self.packets_per_round * (100.0 - packet_loss) / 100.0)
            )
        latency = self._latency(output)
        error_type = None if success else ("UNREACHABLE" if "unreachable" in output.lower() or "无法访问" in output else "TIMEOUT")
        return ProbeResult(
            device.id, checked_at, success, self.packets_per_round,
            successful_attempts, packet_loss, latency, error_type,
            None if success else self._short_error(output),
        )

    def _failure(self, device_id: str, checked_at: datetime,
                 error_type: str, message: str) -> ProbeResult:
        return ProbeResult(device_id, checked_at, False, self.packets_per_round,
                           0, 100.0, None, error_type, message)

    @staticmethod
    def _decode(value: bytes) -> str:
        for encoding in ("utf-8", "gbk", "cp936"):
            try:
                return value.decode(encoding)
            except UnicodeDecodeError:
                continue
        return value.decode(errors="replace")

    @staticmethod
    def _latency(output: str):
        patterns = (
            r"Average\s*=\s*(\d+)ms",
            r"平均\s*=\s*(\d+)ms",
            r"=\s*[\d.]+/[\d.]+/([\d.]+)/",
        )
        for pattern in patterns:
            match = re.search(pattern, output, re.IGNORECASE)
            if match:
                return float(match.group(1))
        return None

    @staticmethod
    def _short_error(output: str) -> str:
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        return (lines[-1] if lines else "ping 失败")[:500]
