"""Heartbeat cadence helper for MAVLink senders."""

from __future__ import annotations


class HeartbeatScheduler:
    """Track when a periodic MAVLink heartbeat is due."""

    def __init__(self, rate_hz: float) -> None:
        if rate_hz <= 0:
            raise ValueError("heartbeat_rate_hz must be greater than zero")
        self.interval_s = 1.0 / rate_hz
        self.next_heartbeat_at = 0.0

    def due(self, now: float) -> bool:
        if now < self.next_heartbeat_at:
            return False
        self.next_heartbeat_at = now + self.interval_s
        return True
