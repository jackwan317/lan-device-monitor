from __future__ import annotations

from app.models import DeviceRuntimeState, DeviceStatus, ProbeResult, StateTransition


class StateMachine:
    def __init__(self, failure_threshold: int, recovery_threshold: int) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_threshold = recovery_threshold

    def apply(self, state: DeviceRuntimeState, result: ProbeResult,
              maintenance: bool = False) -> StateTransition:
        previous = state.status
        state.last_check_at = result.checked_at
        state.updated_at = result.checked_at
        state.last_latency_ms = result.average_latency_ms
        if result.success:
            state.consecutive_successes += 1
            state.consecutive_failures = 0
            state.last_success_at = result.checked_at
            if maintenance:
                state.status = DeviceStatus.MAINTENANCE
            elif previous in (DeviceStatus.OFFLINE, DeviceStatus.RECOVERING):
                state.status = (
                    DeviceStatus.ONLINE
                    if state.consecutive_successes >= self.recovery_threshold
                    else DeviceStatus.RECOVERING
                )
            else:
                state.status = DeviceStatus.ONLINE
        else:
            state.consecutive_failures += 1
            state.consecutive_successes = 0
            state.last_failure_at = result.checked_at
            if maintenance:
                state.status = DeviceStatus.MAINTENANCE
            elif state.consecutive_failures >= self.failure_threshold:
                state.status = DeviceStatus.OFFLINE
            elif previous in (DeviceStatus.OFFLINE, DeviceStatus.RECOVERING):
                state.status = DeviceStatus.OFFLINE
            else:
                state.status = DeviceStatus.SUSPECT_OFFLINE
        return StateTransition(state.device_id, previous, state.status, previous != state.status)
