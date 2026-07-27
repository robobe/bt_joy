"""Clock adapter for the server runtime."""

from __future__ import annotations

import time


class SystemClock:
    """System clock adapter for runtime timestamps."""

    def monotonic(self) -> float:
        return time.monotonic()

    def now_us(self) -> int:
        return time.time_ns() // 1000
