"""Merge raw YAML with CLI overrides and validate server milestone config."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import yaml

from bt_joy.server.config.models import (
    AdapterEventStreamConfig,
    LOG_LEVELS,
    AdapterConfig,
    CliOptions,
    MavlinkListenerConfig,
    RawYamlConfig,
    ServerConfig,
    ServerSocketConfig,
    StreamMonitorConfig,
)

DEFAULT_ADAPTERS: dict[str, dict[str, Any]] = {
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
}


class ConfigValidationError(ValueError):
    """Raised when raw or merged server configuration is invalid."""


class ServerConfigBuilder:
    """Build validated server configuration from raw YAML and CLI options."""

    def build(self, raw_config: RawYamlConfig, cli_options: CliOptions) -> ServerConfig:
        values = dict(raw_config.values)
        server_values = self._optional_mapping(values, "server")
        monitor_values = self._optional_mapping(values, "stream_monitor")
        event_stream_values = self._optional_mapping(values, "adapter_event_stream")
        mavlink_values = self._optional_mapping(values, "mavlink_listener")

        if cli_options.bind_host is not None:
            server_values["bind_host"] = cli_options.bind_host
        if cli_options.bind_port is not None:
            server_values["bind_port"] = cli_options.bind_port
        if cli_options.joystick_timeout_s is not None:
            monitor_values["joystick_timeout_s"] = cli_options.joystick_timeout_s
        if cli_options.log_level is not None:
            values["log_level"] = cli_options.log_level

        return ServerConfig(
            server=ServerSocketConfig(
                bind_host=self._optional_str(server_values, "bind_host", "0.0.0.0"),
                bind_port=self._optional_int(server_values, "bind_port", 9000),
                receive_timeout_s=self._optional_non_negative_float(
                    server_values,
                    "receive_timeout_s",
                    0.02,
                ),
            ),
            stream_monitor=StreamMonitorConfig(
                joystick_timeout_s=self._optional_non_negative_float(
                    monitor_values,
                    "joystick_timeout_s",
                    0.25,
                ),
                keep_alive_timeout_s=self._optional_non_negative_float(
                    monitor_values,
                    "keep_alive_timeout_s",
                    1.0,
                ),
            ),
            adapter_event_stream=AdapterEventStreamConfig(
                enabled=self._optional_bool(event_stream_values, "enabled", True),
                interval_s=self._optional_non_negative_float(
                    event_stream_values,
                    "interval_s",
                    1.0,
                ),
            ),
            mavlink_listener=self._build_mavlink_listener(mavlink_values),
            adapters=self._build_adapters(values),
            log_level=self._optional_log_level(values, "log_level", "INFO"),
            config_path=raw_config.source_path,
        )

    def _build_mavlink_listener(self, values: dict[str, Any]) -> MavlinkListenerConfig:
        channel_count = self._optional_int(values, "channel_count", 18)
        if channel_count < 1 or channel_count > 18:
            raise ConfigValidationError("mavlink_listener.channel_count must be between 1 and 18")
        stage1_timeout_s = self._optional_positive_float(
            values,
            "communication_timeout_stage1_s",
            self._optional_positive_float(values, "communication_timeout_s", 1.0),
        )
        stage2_timeout_s = self._optional_positive_float(
            values,
            "communication_timeout_stage2_s",
            5.0,
        )
        if stage2_timeout_s <= stage1_timeout_s:
            raise ConfigValidationError(
                "mavlink_listener.communication_timeout_stage2_s must be greater than "
                "communication_timeout_stage1_s"
            )
        return MavlinkListenerConfig(
            connection=self._optional_str(
                values,
                "connection",
                "udpin:0.0.0.0:14550",
            ),
            source_system=self._optional_non_negative_int(values, "source_system", 254),
            source_component=self._optional_non_negative_int(values, "source_component", 0),
            heartbeat_rate_hz=self._optional_positive_float(values, "heartbeat_rate_hz", 1.0),
            communication_timeout_stage1_s=stage1_timeout_s,
            communication_timeout_stage2_s=stage2_timeout_s,
            receive_timeout_s=self._optional_positive_float(values, "receive_timeout_s", 0.05),
            channel_count=channel_count,
        )

    def _optional_mapping(self, values: dict[str, Any], key: str) -> dict[str, Any]:
        value = values.get(key, {})
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ConfigValidationError(f"{key} must be a mapping")
        return dict(value)

    def _optional_str(
        self,
        values: dict[str, Any],
        key: str,
        default: str,
    ) -> str:
        value = values.get(key, default)
        if value is None or str(value) == "":
            return default
        return str(value)

    def _optional_int(self, values: dict[str, Any], key: str, default: int) -> int:
        try:
            return int(values.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be an integer") from exc

    def _optional_non_negative_int(
        self,
        values: dict[str, Any],
        key: str,
        default: int,
    ) -> int:
        value = self._optional_int(values, key, default)
        if value < 0:
            raise ConfigValidationError(f"{key} must be greater than or equal to zero")
        return value

    def _optional_positive_float(
        self,
        values: dict[str, Any],
        key: str,
        default: float,
    ) -> float:
        try:
            value = float(values.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be a number") from exc
        if value <= 0:
            raise ConfigValidationError(f"{key} must be greater than zero")
        return value

    def _optional_non_negative_float(
        self,
        values: dict[str, Any],
        key: str,
        default: float,
    ) -> float:
        try:
            value = float(values.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"{key} must be a number") from exc
        if value < 0:
            raise ConfigValidationError(f"{key} must be greater than or equal to zero")
        return value

    def _optional_bool(self, values: dict[str, Any], key: str, default: bool) -> bool:
        value = values.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "yes", "1", "on"}:
                return True
            if normalized in {"false", "no", "0", "off"}:
                return False
        raise ConfigValidationError(f"{key} must be a boolean")

    def _optional_log_level(
        self,
        values: dict[str, Any],
        key: str,
        default: str,
    ) -> str:
        value = str(values.get(key, default)).upper()
        if value not in LOG_LEVELS:
            raise ConfigValidationError(
                f"{key} must be one of {', '.join(LOG_LEVELS)}"
            )
        return value

    def _build_adapters(self, values: dict[str, Any]) -> dict[str, AdapterConfig]:
        adapter_values = values.get("adapters", DEFAULT_ADAPTERS)
        if adapter_values is None:
            return {}
        if not isinstance(adapter_values, dict):
            raise ConfigValidationError("adapters must be a mapping")

        adapters: dict[str, AdapterConfig] = {}
        for name, adapter_data in adapter_values.items():
            if not isinstance(adapter_data, dict):
                raise ConfigValidationError(f"adapters.{name} must be a mapping")
            module = adapter_data.get("module")
            if module is None or str(module) == "":
                raise ConfigValidationError(f"adapters.{name}.module is required")
            config = adapter_data.get("config", {})
            if config is None:
                config = {}
            if not isinstance(config, dict):
                raise ConfigValidationError(f"adapters.{name}.config must be a mapping")
            adapters[str(name)] = AdapterConfig(module=str(module), config=dict(config))
        return adapters


def dump_server_config(config: ServerConfig) -> str:
    """Serialize validated server configuration to design-server YAML."""

    data = asdict(config)
    data.pop("config_path", None)
    return yaml.safe_dump(data, sort_keys=False)
