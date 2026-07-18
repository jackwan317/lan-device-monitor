from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import Device, ProbeResult


class PingProbe(ABC):
    @abstractmethod
    async def probe(self, device: Device) -> ProbeResult:
        raise NotImplementedError
