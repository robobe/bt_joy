"""Server-side MAVLink listener configuration and events."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple


class CommunicationTimeoutStage(str, Enum):
    STAGE1 = "stage1"
    STAGE2 = "stage2"


class RcChannelsOverrideEvent(NamedTuple):
    channels: tuple[int, ...]
    target_system: int
    target_component: int
    source_system: int
    source_component: int
    received_at: float


class NoCommunicationEvent(NamedTuple):
    last_seen_at: float | None
    timeout_s: float
    detected_at: float
    stage: CommunicationTimeoutStage


class CommunicationResumedEvent(NamedTuple):
    last_seen_at: float | None
    resumed_at: float
    previous_stage: CommunicationTimeoutStage


@dataclass(frozen=True)
class MavlinkServerConfig:
    connection: str = "udpin:0.0.0.0:14550"
    source_system: int = 254
    source_component: int = 0
    heartbeat_rate_hz: float = 1.0
    communication_timeout_stage1_s: float = 1.0
    communication_timeout_stage2_s: float = 5.0
    receive_timeout_s: float = 0.05
    channel_count: int = 18
