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
    heartbeat_rate_hz: float = 1.0
    channel_count: int = 18

