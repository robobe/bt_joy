"""Keep alive request scheduling and response tracking for the client runtime."""

from __future__ import annotations

from dataclasses import dataclass

from bt_joy.protocol import pack_keepalive_request, unpack_keepalive_response

MAX_SEQUENCE = 0xFFFFFFFF


@dataclass(frozen=True)
class KeepAliveRequest:
    sequence: int
    timestamp_us: int
    packet: bytes


@dataclass(frozen=True)
class KeepAliveEvent:
    kind: str
    sequence: int | None = None
    latency_ms: float | None = None
    message: str = ""


@dataclass
class _PendingRequest:
    timestamp_us: int
    sent_at: float
    deadline: float


class KeepAliveService:
    """Schedule keep alive packets and validate echoed responses."""

    def __init__(
        self,
        rate_hz: float,
        timeout_sec: float,
        high_latency_threshold_ms: float,
    ) -> None:
        if rate_hz <= 0:
            raise ValueError("keep_alive_rate_hz must be greater than 0")
        if timeout_sec <= 0:
            raise ValueError("keep_alive_timeout_sec must be greater than 0")
        if high_latency_threshold_ms < 0:
            raise ValueError("high_latency_threshold_ms must be non-negative")
        self.interval_sec = 1.0 / rate_hz
        self.timeout_sec = timeout_sec
        self.high_latency_threshold_ms = high_latency_threshold_ms
        self.sequence = 0
        self.next_request_at = 0.0
        self.pending: dict[int, _PendingRequest] = {}

    def next_request(self, now: float, timestamp_us: int) -> KeepAliveRequest | None:
        """Return the next due request and advance the send-attempt sequence."""

        if now < self.next_request_at:
            return None
        sequence = self.sequence
        self.sequence = (self.sequence + 1) & MAX_SEQUENCE
        self.next_request_at = now + self.interval_sec
        return KeepAliveRequest(
            sequence=sequence,
            timestamp_us=timestamp_us,
            packet=pack_keepalive_request(sequence, timestamp_us),
        )

    def record_sent(self, request: KeepAliveRequest, now: float) -> None:
        self.pending[request.sequence] = _PendingRequest(
            timestamp_us=request.timestamp_us,
            sent_at=now,
            deadline=now + self.timeout_sec,
        )

    def observe_response(self, packet: bytes, now: float) -> KeepAliveEvent | None:
        try:
            sequence, client_sent_at, _server_received_at, _delay_us = unpack_keepalive_response(packet)
        except ValueError as exc:
            return KeepAliveEvent(kind="malformed", message=str(exc))

        pending = self.pending.get(sequence)
        if pending is None:
            return KeepAliveEvent(kind="unexpected", sequence=sequence)
        if pending.timestamp_us != client_sent_at:
            return KeepAliveEvent(kind="mismatch", sequence=sequence)

        del self.pending[sequence]
        latency_ms = max(0.0, (now - pending.sent_at) * 1000.0)
        if latency_ms > self.high_latency_threshold_ms:
            return KeepAliveEvent(kind="high_latency", sequence=sequence, latency_ms=latency_ms)
        return KeepAliveEvent(kind="healthy", sequence=sequence, latency_ms=latency_ms)

    def expire(self, now: float) -> list[KeepAliveEvent]:
        expired = [
            sequence
            for sequence, pending in self.pending.items()
            if now >= pending.deadline
        ]
        events: list[KeepAliveEvent] = []
        for sequence in expired:
            del self.pending[sequence]
            events.append(KeepAliveEvent(kind="timeout", sequence=sequence))
        return events
