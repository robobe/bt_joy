"""UDP receive loop for the redesigned server runtime."""

from __future__ import annotations

from dataclasses import dataclass
import logging

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy.protocol import (
    is_keepalive_request,
    pack_adapter_event,
    pack_keepalive_response,
    unpack_frame,
    unpack_keepalive_request,
)
from bt_joy.server.config.models import ServerConfig
from bt_joy.server.runtime.ports import Address, Clock, PacketTransport, ServerOutputAdapter


@dataclass
class ServerRuntimeState:
    latest_client_address: Address | None = None
    last_joystick_at: float | None = None
    last_keepalive_at: float | None = None
    failsafe_reason: str | None = None
    last_event_stream_at: float | None = None


class ServerApplication:
    """Process UDP packets, keepalive echo, and stream timeout state."""

    MAX_EVENT_SEQUENCE = 0xFFFFFFFF

    def __init__(
        self,
        config: ServerConfig,
        transport: PacketTransport,
        adapter: ServerOutputAdapter,
        clock: Clock,
    ) -> None:
        self.config = config
        self.transport = transport
        self.adapter = adapter
        self.clock = clock
        self.state = ServerRuntimeState()
        self.event_sequence = 0

    def run(self) -> None:
        try:
            while True:
                self.process_once()
        except KeyboardInterrupt:
            logger.info("stopping server")
        finally:
            self.transport.close()

    def process_once(self) -> None:
        received = self.transport.receive()
        if received is None:
            self._evaluate_stream_monitor()
            self.adapter.tick()
            self._drain_adapter_events()
            return

        payload, address = received
        if is_keepalive_request(payload):
            self._handle_keepalive(payload, address)
        else:
            self._handle_joystick(payload, address)

        self._evaluate_stream_monitor()
        self.adapter.tick()
        self._drain_adapter_events()

    def _handle_keepalive(self, payload: bytes, address: Address) -> None:
        received_at_us = self.clock.now_us()
        try:
            sequence, client_sent_at = unpack_keepalive_request(payload)
        except ValueError as exc:
            logger.warning(
                "from {}:{} invalid keepalive packet: {}",
                address[0],
                address[1],
                exc,
            )
            logger.debug("invalid keepalive payload hex={}", payload.hex())
            return

        self.state.latest_client_address = address
        self.state.last_keepalive_at = self.clock.monotonic()
        self.transport.send(
            pack_keepalive_response(sequence, client_sent_at, received_at_us),
            address,
        )
        logger.debug("keepalive seq={} source={}:{}", sequence, address[0], address[1])

    def _handle_joystick(self, payload: bytes, address: Address) -> None:
        try:
            sequence, frame_timestamp_us, channels = unpack_frame(payload)
        except ValueError as exc:
            logger.warning(
                "from {}:{} invalid joystick packet: {}",
                address[0],
                address[1],
                exc,
            )
            logger.debug("invalid joystick payload hex={}", payload.hex())
            return

        self.state.latest_client_address = address
        self.state.last_joystick_at = self.clock.monotonic()
        self.adapter.write_channels(channels, sequence, frame_timestamp_us)

    def _evaluate_stream_monitor(self) -> None:
        now = self.clock.monotonic()
        reason = self._stale_reason(now)
        if reason is not None and self.state.failsafe_reason != reason:
            self.state.failsafe_reason = reason
            logger.warning("server entering failsafe: {}", reason)
            self.adapter.enter_failsafe(reason)
            return
        if reason is None and self.state.failsafe_reason is not None:
            previous_reason = self.state.failsafe_reason
            self.state.failsafe_reason = None
            logger.info("server exiting failsafe: {}", previous_reason)
            self.adapter.exit_failsafe()

    def _drain_adapter_events(self) -> None:
        stream_config = self.config.adapter_event_stream
        if not stream_config.enabled:
            return

        now = self.clock.monotonic()
        if not self._event_stream_due(now, stream_config.interval_s):
            return

        events = self.adapter.drain_events()
        address = self.state.latest_client_address
        if address is None:
            return

        for event in events:
            payload = pack_adapter_event(
                event.name,
                event.payload,
                self.event_sequence,
                self.clock.now_us(),
            )
            self.event_sequence = (self.event_sequence + 1) & self.MAX_EVENT_SEQUENCE
            try:
                self.transport.send(payload, address)
            except OSError as exc:
                logger.warning(
                    "failed to send adapter event {} to {}:{}: {}",
                    event.name,
                    address[0],
                    address[1],
                    exc,
                )

    def _event_stream_due(self, now: float, interval_s: float) -> bool:
        last_stream_at = self.state.last_event_stream_at
        if last_stream_at is None:
            self.state.last_event_stream_at = now
            return interval_s <= 0
        if now - last_stream_at < interval_s:
            return False
        self.state.last_event_stream_at = now
        return True

    def _stale_reason(self, now: float) -> str | None:
        joystick_stale = self._is_stale(
            self.state.last_joystick_at,
            self.config.stream_monitor.joystick_timeout_s,
            now,
        )
        keepalive_stale = self._is_stale(
            self.state.last_keepalive_at,
            self.config.stream_monitor.keep_alive_timeout_s,
            now,
        )
        if joystick_stale and keepalive_stale:
            return "stream_timeout"
        if joystick_stale:
            return "joystick_timeout"
        return None

    def _is_stale(self, last_seen_at: float | None, timeout_s: float, now: float) -> bool:
        if last_seen_at is None or timeout_s <= 0:
            return False
        return now - last_seen_at >= timeout_s
