"""Runtime protocols for the redesigned server loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


Address = tuple[str, int]


class PacketTransport(Protocol):
    def receive(self) -> tuple[bytes, Address] | None:
        ...

    def send(self, payload: bytes, address: Address) -> None:
        ...

    def close(self) -> None:
        ...


class Clock(Protocol):
    def monotonic(self) -> float:
        ...

    def now_us(self) -> int:
        ...


@dataclass(frozen=True)
class AdapterEvent:
    name: str
    payload: dict[str, object]


class OutputAdapter(Protocol):
    """Sink for parsed joystick channel frames."""

    def __enter__(self) -> "OutputAdapter":
        ...

    def __exit__(self, *_exc: object) -> None:
        ...

    def startup_check(self) -> None:
        ...

    def write_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        ...

    def enter_failsafe(self, reason: str) -> None:
        ...

    def exit_failsafe(self) -> None:
        ...

    def tick(self) -> None:
        ...


class ServerOutputAdapter(OutputAdapter, Protocol):
    """Runtime output adapter with server metadata and event streaming."""

    def __enter__(self) -> "ServerOutputAdapter":
        ...

    def name(self) -> str:
        ...

    def version(self) -> str:
        ...

    def drain_events(self) -> list[AdapterEvent]:
        ...
