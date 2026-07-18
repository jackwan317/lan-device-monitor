from app.models import DeviceRuntimeState, DeviceStatus, IncidentType
from app.monitoring.correlation import CorrelationEngine
from conftest import make_config


def states(config, **statuses):
    values = {}
    for device in config.devices:
        values[device.id] = DeviceRuntimeState(
            device.id, statuses.get(device.id, DeviceStatus.ONLINE)
        )
    return values


def types(decisions):
    return {item.incident_type for item in decisions}


def test_terminal_only_creates_terminal_incident(tmp_path):
    config = make_config(tmp_path)
    decisions = CorrelationEngine().evaluate(
        config, states(config, vc1=DeviceStatus.OFFLINE)
    )
    assert types(decisions) == {IncidentType.TERMINAL_UNREACHABLE}


def test_switch_and_terminal_create_one_group_incident(tmp_path):
    config = make_config(tmp_path)
    decisions = CorrelationEngine().evaluate(
        config,
        states(config, sw1=DeviceStatus.OFFLINE, vc1=DeviceStatus.OFFLINE),
    )
    assert types(decisions) == {IncidentType.GROUP_UNREACHABLE}


def test_switch_offline_terminal_online_is_management_incident(tmp_path):
    config = make_config(tmp_path)
    decisions = CorrelationEngine().evaluate(
        config, states(config, sw1=DeviceStatus.OFFLINE)
    )
    assert types(decisions) == {IncidentType.SWITCH_MANAGEMENT_UNREACHABLE}


def test_core_offline_suppresses_downstream(tmp_path):
    config = make_config(tmp_path)
    decisions = CorrelationEngine().evaluate(
        config,
        states(config, core=DeviceStatus.OFFLINE, vc1=DeviceStatus.OFFLINE),
    )
    assert IncidentType.CORE_PATH_UNREACHABLE in types(decisions)
    terminal = next(
        item for item in decisions
        if item.incident_type == IncidentType.TERMINAL_UNREACHABLE
    )
    assert terminal.suppressed_by_key == "core-path"


def test_mass_failure_creates_summary_and_suppresses_details(tmp_path):
    config = make_config(tmp_path, batch_failure_ratio=0.5)
    decisions = CorrelationEngine().evaluate(
        config,
        states(config, sw1=DeviceStatus.OFFLINE, vc1=DeviceStatus.OFFLINE),
    )
    assert IncidentType.MASS_UNREACHABLE in types(decisions)
    group = next(item for item in decisions if item.incident_type == IncidentType.GROUP_UNREACHABLE)
    assert group.suppressed_by_key == "mass-unreachable"
