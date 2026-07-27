"""Dataclasses for validated MAVLink runtime configuration."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MavlinkClientConfig:
    connection: str
    source_system: int = 255
    source_component: int = 0
    target_system: int = 1
    target_component: int = 1
    server_heartbeat_source_system: int = 254
    server_heartbeat_source_component: int = 0
    heartbeat_rate_hz: float = 1.0
    server_heartbeat_timeout_s: float = 1.0
    channel_count: int = 18
