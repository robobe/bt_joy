"""YAML file loading and default creation for raw server configuration."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import yaml

from bt_joy.server.config.models import RawYamlConfig


DEFAULT_SERVER_CONFIG: dict[str, object] = {
    "server": {
        "bind_host": "0.0.0.0",
        "bind_port": 9000,
        "receive_timeout_s": 0.02,
    },
    "stream_monitor": {
        "joystick_timeout_s": 0.25,
        "keep_alive_timeout_s": 1.0,
    },
    "adapter_event_stream": {
        "enabled": True,
        "interval_s": 1.0,
    },
    "mavlink_listener": {
        "connection": "udpin:0.0.0.0:14550",
        "source_system": 254,
        "source_component": 0,
        "heartbeat_rate_hz": 1.0,
        "communication_timeout_stage1_s": 1.0,
        "communication_timeout_stage2_s": 5.0,
        "receive_timeout_s": 0.05,
        "channel_count": 18,
    },
    "adapters": {
        "mock": {
            "module": "bt_joy.server.adapters.mock",
            "config": {
                "failsafe_channels": [
                    1500,
                    1500,
                    1000,
                    1500,
                    1000,
                    1000,
                    1000,
                    1000,
                ],
            },
        },
    },
}


class ConfigLoadError(ValueError):
    """Raised when raw server YAML cannot be loaded."""


class YamlConfigLoader:
    """Load raw server YAML from a path or from built-in defaults."""

    def load(self, config_path: Path | None) -> RawYamlConfig:
        if config_path is None:
            return RawYamlConfig(deepcopy(DEFAULT_SERVER_CONFIG), None)
        return self._load_yaml_mapping(config_path.expanduser())

    def _load_yaml_mapping(self, path: Path) -> RawYamlConfig:
        try:
            with path.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except OSError as exc:
            raise ConfigLoadError(f"failed to read server config {path}: {exc}") from exc
        except yaml.YAMLError as exc:
            raise ConfigLoadError(f"failed to parse server config {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigLoadError(f"server config must be a YAML mapping: {path}")
        return RawYamlConfig(data, path.resolve())


def load_yaml_config(config_path: Path | None) -> RawYamlConfig:
    """Load raw server YAML with the default loader."""

    return YamlConfigLoader().load(config_path)
