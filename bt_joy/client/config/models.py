"""Dataclasses for client CLI input, raw YAML, validated config, and simple state."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LOG_LEVELS = ("TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL")


def default_backend_config() -> dict[str, Any]:
    return {
        "connection": "udpout:127.0.0.1:14550",
        "source_system": 255,
        "source_component": 0,
        "target_system": 1,
        "target_component": 1,
        "server_heartbeat_source_system": 254,
        "server_heartbeat_source_component": 0,
        "heartbeat_rate_hz": 1.0,
        "channel_count": 18,
    }


class CommandName:
    VERSION = "version"
    DUMP_CONFIG = "dump_config"
    RUN = "run"
    SHOW = "show"
    JTEST = "jtest"
    CALIBRATION = "calibration"
    CONFIG_BACKED = frozenset((DUMP_CONFIG, RUN, SHOW, CALIBRATION))


@dataclass(frozen=True)
class CliOptions:
    command: str
    config_path: Path | None = None
    log_level: str | None = None
    device_path: str | None = None
    output_dir: Path | None = None
    poll_rate_hz: float | None = None
    keep_alive_rate_hz: float | None = None
    keep_alive_timeout_sec: float | None = None


@dataclass(frozen=True)
class RawYamlConfig:
    values: dict[str, Any]
    source_path: Path | None = None


@dataclass(frozen=True)
class PluginConfig:
    module: str
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BackendConfig:
    type: str = "mavlink"
    config: dict[str, Any] = field(default_factory=default_backend_config)


@dataclass(frozen=True)
class ClientConfig:
    device_path: str
    mapping_path: str
    poll_rate_hz: float
    server_host: str
    server_port: int
    keep_alive_rate_hz: float
    keep_alive_timeout_sec: float
    high_latency_threshold_ms: float = 100.0
    backend: BackendConfig = field(default_factory=BackendConfig)
    notification_publisher: tuple[PluginConfig, ...] = field(
        default_factory=lambda: (PluginConfig("console"),)
    )
    server_event_handler: PluginConfig = field(
        default_factory=lambda: PluginConfig("server_events_stdout")
    )
    log_level: str = "INFO"
    joystick_name: str | None = None
    config_path: Path | None = None


@dataclass(frozen=True)
class ChannelConfig:
    name: str
    source: str
    index: int | None = None
    value: int | None = None
    in_min: int = -32767
    in_max: int = 32767
    out_min: int = 1000
    out_max: int = 2000
    off: int = 1000
    on: int = 2000
    deadband: float = 0.0
    invert: bool = False


@dataclass
class JoystickState:
    axes: list[int] = field(default_factory=list)
    buttons: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class ServerEvent:
    sequence: int
    timestamp_us: int
    name: str
    payload: dict[str, Any]
