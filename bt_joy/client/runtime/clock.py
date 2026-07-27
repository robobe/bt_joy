"""Clock adapter for the client runtime."""

from __future__ import annotations

import time


class SystemClock:
    """Runtime clock backed by Python time functions."""

    def monotonic(self) -> float:
        return time.monotonic()

    def timestamp_us(self) -> int:
        return time.time_ns() // 1000

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)
