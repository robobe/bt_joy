"""Protocols for client adapters used by runtime business logic."""

from __future__ import annotations

from typing import Any
from typing import Protocol
from typing import runtime_checkable

from bt_joy.client.config.models import JoystickState


class JoystickInput(Protocol):
    def read_state(self) -> JoystickState:
        """Return the latest joystick state."""


class PacketTransport(Protocol):
    def __enter__(self) -> "PacketTransport":
        """Open the transport."""

    def __exit__(self, *_exc: object) -> None:
        """Close the transport."""

    def send(self, packet: bytes) -> None:
        """Send one encoded packet."""

    def receive_available(self) -> list[object]:
        """Return currently available packets without blocking."""


class ClientBackend(Protocol):
    def __enter__(self) -> "ClientBackend":
        """Open the backend."""

    def __exit__(self, *_exc: object) -> None:
        """Close the backend."""

    def send_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        """Send one mapped channel frame."""

    def tick(self, now: float, timestamp_us: int) -> list[object]:
        """Run due backend work and return backend events."""


class Clock(Protocol):
    def monotonic(self) -> float:
        """Return monotonic seconds."""

    def timestamp_us(self) -> int:
        """Return wall-clock timestamp in microseconds."""

    def sleep(self, seconds: float) -> None:
        """Sleep for the requested duration."""


@runtime_checkable
class NotificationPublisher(Protocol):
    def __enter__(self) -> "NotificationPublisher":
        """Open the publisher."""

    def __exit__(self, *_exc: object) -> None:
        """Close the publisher."""

    def name(self) -> str:
        """Return the publisher name."""

    def version(self) -> str:
        """Return the publisher version."""

    def setup(self, config: dict[str, Any]) -> None:
        """Configure the publisher after construction."""

    def publish(self, event: object) -> None:
        """Publish one notification event."""


@runtime_checkable
class PluginHandler(Protocol):
    def __enter__(self) -> "PluginHandler":
        """Open the handler."""

    def __exit__(self, *_exc: object) -> None:
        """Close the handler."""

    def name(self) -> str:
        """Return the handler name."""

    def version(self) -> str:
        """Return the handler version."""

    def setup(self, config: dict[str, Any]) -> None:
        """Configure the plugin after construction."""

    def handle_event(
        self,
        sequence: int,
        timestamp_us: int,
        name: str,
        payload: dict[str, Any],
    ) -> None:
        """Handle one decoded server adapter event."""
