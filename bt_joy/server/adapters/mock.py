"""Local mock output adapter for the redesigned server."""

from __future__ import annotations

import logging

VERSION = "0.1.0"

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy.server.runtime.ports import AdapterEvent


class MockOutputAdapter:
    """In-process adapter that records and logs server output callbacks."""

    def __init__(self, config: dict[str, object] | None = None) -> None:
        self.config = dict(config or {})
        self.channel_writes: list[tuple[list[int], int, int]] = []
        self.failsafe_entries: list[str] = []
        self.failsafe_exits = 0
        self.ticks = 0

    def __enter__(self) -> "MockOutputAdapter":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "mock"

    def version(self) -> str:
        return VERSION

    def startup_check(self) -> None:
        _log("info", "mock adapter startup check passed")

    def write_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        self.channel_writes.append((list(channels), sequence, timestamp_us))
        _log(
            "debug",
            f"mock adapter received channels seq={sequence} "
            f"timestamp_us={timestamp_us} channels={channels}",
        )

    def enter_failsafe(self, reason: str) -> None:
        self.failsafe_entries.append(reason)
        _log("warning", f"mock adapter entering failsafe: {reason}")

    def exit_failsafe(self) -> None:
        self.failsafe_exits += 1
        _log("info", "mock adapter exiting failsafe")

    def tick(self) -> None:
        self.ticks += 1

    def drain_events(self) -> list[AdapterEvent]:
        return [
            AdapterEvent(
                name="mock_status",
                payload={
                    "channel_writes": len(self.channel_writes),
                    "failsafe_entries": len(self.failsafe_entries),
                    "failsafe_exits": self.failsafe_exits,
                    "severity": "info",
                    "ticks": self.ticks,
                },
            )
        ]


def create_adapter(config: dict[str, object] | None = None) -> MockOutputAdapter:
    """Factory used by the local adapter loader."""

    return MockOutputAdapter(config)


def _log(level: str, message: str) -> None:
    log_method = getattr(logger, level, None)
    if callable(log_method):
        log_method(message)
