from pathlib import Path

import pytest

from app.config import ConfigError, load_config


def test_example_config_loads_without_secrets():
    path = Path(__file__).parents[1] / "config" / "config.example.yaml"
    config = load_config(str(path))
    assert len(config.devices) == 5
    assert config.probe.failure_threshold == 3


def test_duplicate_ip_is_rejected(tmp_path):
    path = Path(__file__).parents[1] / "config" / "config.example.yaml"
    contents = path.read_text(encoding="utf-8").replace(
        "ip: 192.168.1.20", "ip: 192.168.1.10"
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(contents, encoding="utf-8")
    with pytest.raises(ConfigError, match="设备 IP 重复"):
        load_config(str(bad))
