"""Merge raw YAML with CLI overrides and validate client runtime config."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import yaml

from bt_joy.client.config.models import (
    BackendConfig,
    LOG_LEVELS,
    CliOptions,
    ClientConfig,
    PluginConfig,
    RawYamlConfig,
)

DEFAULT_DEVICE_PATH = "/dev/input/js0"
DEFAULT_SERVER_HOST = "127.0.0.1"
DEFAULT_SERVER_PORT = 9000
DEFAULT_MAVLINK_BACKEND = {
    "type": "mavlink",
    "config": {
        "connection": "udpout:127.0.0.1:14550",
            "source_system": 255,
            "source_component": 0,
            "target_system": 1,
            "target_component": 1,
            "server_heartbeat_source_system": 254,
            "server_heartbeat_source_component": 0,
            "heartbeat_rate_hz": 1.0,
            "channel_count": 18,
        },
}


class ConfigValidationError(ValueError):
    """Raised when raw or merged client configuration is invalid."""


class ClientConfigBuilder:
    """Build validated client configuration from raw YAML and CLI options."""

    def build(self, raw_config: RawYamlConfig, cli_options: CliOptions) -> ClientConfig:
        values = dict(raw_config.values)

        if cli_options.device_path is not None:
            values["device_path"] = cli_options.device_path
        if cli_options.poll_rate_hz is not None:
            values["poll_rate_hz"] = cli_options.poll_rate_hz
        if cli_options.keep_alive_rate_hz is not None:
            values["keep_alive_rate_hz"] = cli_options.keep_alive_rate_hz
        if cli_options.keep_alive_timeout_sec is not None:
            values["keep_alive_timeout_sec"] = cli_options.keep_alive_timeout_sec
        if cli_options.log_level is not None:
            values["log_level"] = cli_options.log_level

        config = ClientConfig(
            device_path=self._optional_str(values, "device_path", DEFAULT_DEVICE_PATH),
            mapping_path=str(self._resolve_mapping_path(
                self._required_str(values, "mapping_path"),
                raw_config.source_path,
            )),
            poll_rate_hz=self._required_positive_float(values, "poll_rate_hz"),
            server_host=self._optional_str(values, "server_host", DEFAULT_SERVER_HOST),
            server_port=self._optional_int(values, "server_port", DEFAULT_SERVER_PORT),
            keep_alive_rate_hz=self._optional_positive_float(values, "keep_alive_rate_hz", 1.0),
            keep_alive_timeout_sec=self._optional_positive_float(
                values,
                "keep_alive_timeout_sec",
                1.0,
            ),
            high_latency_threshold_ms=self._optional_non_negative_float(
                values,
                "high_latency_threshold_ms",
                100.0,
            ),
            backend=self._build_backend(values),
            notification_publisher=self._build_notification_publishers(values),
            server_event_handler=self._build_server_event_handler(values),
            log_level=self._optional_log_level(values, "log_level", "INFO"),
            joystick_name=(
                None if values.get("joystick_name") is None else str(values["joystick_name"])
            ),
            config_path=raw_config.source_path,
        )
        return config

    def _build_backend(self, values: dict) -> BackendConfig:
        raw_backend = values.get("backend")
        if raw_backend is None:
            if "server_host" in values or "server_port" in values:
                return BackendConfig(
                    type="udp",
                    config={
                        "server_host": self._optional_str(
                            values,
                            "server_host",
                            DEFAULT_SERVER_HOST,
                        ),
                        "server_port": self._optional_int(
                            values,
                            "server_port",
                            DEFAULT_SERVER_PORT,
                        ),
                    },
                )
            raw_backend = DEFAULT_MAVLINK_BACKEND

        if not isinstance(raw_backend, dict):
            raise ConfigValidationError("backend must be a mapping")
        backend_type = raw_backend.get("type")
        if not isinstance(backend_type, str) or backend_type == "":
            raise ConfigValidationError("backend.type is required")
        normalized_type = backend_type.lower()
        config = raw_backend.get("config", {})
        if config is None:
            config = {}
        if not isinstance(config, dict):
            raise ConfigValidationError("backend.config must be a mapping")

        if normalized_type == "udp":
            return BackendConfig(
                type="udp",
                config={
                    "server_host": self._optional_str(config, "server_host", DEFAULT_SERVER_HOST),
                    "server_port": self._optional_int(config, "server_port", DEFAULT_SERVER_PORT),
                },
            )
        if normalized_type == "mavlink":
            return BackendConfig(type="mavlink", config=self._validate_mavlink_backend(config))
        raise ConfigValidationError("backend.type must be one of udp, mavlink")

    def _validate_mavlink_backend(self, values: dict) -> dict:
        channel_count = self._optional_int(values, "channel_count", 18)
        if channel_count <= 0 or channel_count > 18:
            raise ConfigValidationError("backend.config.channel_count must be between 1 and 18")
        return {
            "connection": self._required_str(values, "connection"),
            "source_system": self._optional_int(values, "source_system", 255),
            "source_component": self._optional_int(values, "source_component", 0),
            "target_system": self._optional_int(values, "target_system", 1),
            "target_component": self._optional_int(values, "target_component", 1),
            "server_heartbeat_source_system": self._optional_int(
                values,
                "server_heartbeat_source_system",
                254,
            ),
            "server_heartbeat_source_component": self._optional_int(
                values,
                "server_heartbeat_source_component",
                0,
            ),
            "heartbeat_rate_hz": self._optional_positive_float(
                values,
                "heartbeat_rate_hz",
                1.0,
            ),
            "channel_count": channel_count,
        }

    def _build_server_event_handler(self, values: dict) -> PluginConfig:
        value = values.get("server_event_handler", "server_events_stdout")
        if isinstance(value, str):
            if value == "":
                raise ConfigValidationError("server_event_handler must be a non-empty string")
            return PluginConfig(module=value, config={})
        if not isinstance(value, dict):
            raise ConfigValidationError("server_event_handler must be a string or mapping")

        module = value.get("module")
        if not isinstance(module, str) or module == "":
            raise ConfigValidationError("server_event_handler.module is required")
        plugin_config = value.get("config", {})
        if plugin_config is None:
            plugin_config = {}
        if not isinstance(plugin_config, dict):
            raise ConfigValidationError("server_event_handler.config must be a mapping")
        return PluginConfig(module=module, config=dict(plugin_config))

    def _build_notification_publishers(self, values: dict) -> tuple[PluginConfig, ...]:
        value = values.get("notification_publisher", "console")
        if isinstance(value, list):
            if not value:
                raise ConfigValidationError("notification_publisher must not be empty")
            return tuple(
                self._build_plugin_config(item, f"notification_publisher[{index}]")
                for index, item in enumerate(value)
            )
        return (self._build_plugin_config(value, "notification_publisher"),)

    def _build_plugin_config(self, value: object, field_name: str) -> PluginConfig:
        if isinstance(value, str):
            if value == "":
                raise ConfigValidationError(f"{field_name} must be a non-empty string")
            return PluginConfig(module=value, config={})
        if not isinstance(value, dict):
            raise ConfigValidationError(f"{field_name} must be a string or mapping")

        module = value.get("module")
        if not isinstance(module, str) or module == "":
            raise ConfigValidationError(f"{field_name}.module is required")
        plugin_config = value.get("config", {})
        if plugin_config is None:
            plugin_config = {}
        if not isinstance(plugin_config, dict):
            raise ConfigValidationError(f"{field_name}.config must be a mapping")
        return PluginConfig(module=module, config=dict(plugin_config))

    def _required_str(self, values: dict, key: str) -> str:
        value = values.get(key)
        if value is None or str(value) == "":
            raise ConfigValidationError(f"{key} is required")
        return str(value)

    def _optional_str(self, values: dict, key: str, default: str) -> str:
        value = values.get(key, default)
        if value is None or str(value) == "":
            return default
        return str(value)

    def _required_int(self, values: dict, key: str) -> int:
        if key not in values:
            raise ConfigValidationError(f"{key} is required")
        try:
            return int(values[key])
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be an integer") from exc

    def _optional_int(self, values: dict, key: str, default: int) -> int:
        try:
            return int(values.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be an integer") from exc

    def _required_positive_float(self, values: dict, key: str) -> float:
        if key not in values:
            raise ConfigValidationError(f"{key} is required")
        try:
            value = float(values[key])
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be a number") from exc
        if value <= 0:
            raise ConfigValidationError(f"{key} must be greater than zero")
        return value

    def _optional_positive_float(self, values: dict, key: str, default: float) -> float:
        try:
            value = float(values.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be a number") from exc
        if value <= 0:
            raise ConfigValidationError(f"{key} must be greater than zero")
        return value

    def _optional_non_negative_float(self, values: dict, key: str, default: float) -> float:
        try:
            value = float(values.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be a number") from exc
        if value < 0:
            raise ConfigValidationError(f"{key} must be greater than or equal to zero")
        return value

    def _optional_log_level(self, values: dict, key: str, default: str) -> str:
        value = str(values.get(key, default)).upper()
        if value not in LOG_LEVELS:
            raise ConfigValidationError(
                f"{key} must be one of {', '.join(LOG_LEVELS)}"
            )
        return value

    def _resolve_mapping_path(self, mapping_path: str, config_path: Path | None) -> Path:
        path = Path(mapping_path).expanduser()
        if path.is_absolute():
            return path
        if config_path is None:
            return path
        return (config_path.parent / path).resolve()


def dump_client_config(config: ClientConfig) -> str:
    """Serialize validated client configuration to YAML."""

    data = asdict(config)
    data["notification_publisher"] = list(data["notification_publisher"])
    if config.config_path is not None:
        data["config_path"] = str(config.config_path)
    return yaml.safe_dump(data, sort_keys=False)
