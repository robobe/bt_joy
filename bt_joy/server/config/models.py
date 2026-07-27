"""Dataclasses for server CLI input, raw YAML, and validated config."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LOG_LEVELS = ("TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL")


class CommandName:
    VERSION = "version"
    DUMP_CONFIG = "dump_config"
    RUN = "run"
    RUN_MAVLINK = "run_mavlink"
    CONFIG_BACKED = frozenset((DUMP_CONFIG, RUN, RUN_MAVLINK))


@dataclass(frozen=True)
class CliOptions:
    command: str
    config_path: Path | None = None
    log_level: str | None = None
    bind_host: str | None = None
    bind_port: int | None = None
    joystick_timeout_s: float | None = None


@dataclass(frozen=True)
class RawYamlConfig:
    values: dict[str, Any]
    source_path: Path | None = None


@dataclass(frozen=True)
class ServerSocketConfig:
    bind_host: str = "0.0.0.0"
    bind_port: int = 9000
    receive_timeout_s: float = 0.02


@dataclass(frozen=True)
class StreamMonitorConfig:
    joystick_timeout_s: float = 0.25
    keep_alive_timeout_s: float = 1.0


@dataclass(frozen=True)
class AdapterEventStreamConfig:
    enabled: bool = True
    interval_s: float = 1.0


@dataclass(frozen=True)
class AdapterConfig:
    module: str
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MavlinkListenerConfig:
    connection: str = "udpin:0.0.0.0:14550"
    source_system: int = 254
    source_component: int = 0
    heartbeat_rate_hz: float = 1.0
    communication_timeout_stage1_s: float = 1.0
    communication_timeout_stage2_s: float = 5.0
    receive_timeout_s: float = 0.05
    channel_count: int = 18


@dataclass(frozen=True)
class ServerConfig:
    server: ServerSocketConfig = ServerSocketConfig()
    stream_monitor: StreamMonitorConfig = StreamMonitorConfig()
    adapter_event_stream: AdapterEventStreamConfig = AdapterEventStreamConfig()
    mavlink_listener: MavlinkListenerConfig = MavlinkListenerConfig()
    adapters: dict[str, AdapterConfig] = field(default_factory=dict)
    log_level: str = "INFO"
    config_path: Path | None = None
