from datetime import datetime, timezone

from app.models import DeviceRuntimeState, DeviceStatus, ProbeResult
from app.monitoring.state_machine import StateMachine


def result(success):
    return ProbeResult(
        "device", datetime.now(timezone.utc), success, 2,
        2 if success else 0, 0 if success else 100,
    )


def test_failure_and_recovery_thresholds():
    machine = StateMachine(failure_threshold=3, recovery_threshold=2)
    state = DeviceRuntimeState("device")

    machine.apply(state, result(False))
    assert state.status == DeviceStatus.SUSPECT_OFFLINE
    machine.apply(state, result(False))
    assert state.status == DeviceStatus.SUSPECT_OFFLINE
    machine.apply(state, result(False))
    assert state.status == DeviceStatus.OFFLINE

    machine.apply(state, result(True))
    assert state.status == DeviceStatus.RECOVERING
    machine.apply(state, result(True))
    assert state.status == DeviceStatus.ONLINE


def test_success_resets_failure_counter():
    machine = StateMachine(3, 2)
    state = DeviceRuntimeState("device")
    machine.apply(state, result(False))
    machine.apply(state, result(True))
    assert state.status == DeviceStatus.ONLINE
    assert state.consecutive_failures == 0
    assert state.consecutive_successes == 1


def test_maintenance_continues_counting_without_offline_state():
    machine = StateMachine(1, 1)
    state = DeviceRuntimeState("device")
    machine.apply(state, result(False), maintenance=True)
    assert state.status == DeviceStatus.MAINTENANCE
    assert state.consecutive_failures == 1
