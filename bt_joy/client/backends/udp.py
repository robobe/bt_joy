"""Client backend for the bt_joy UDP wire protocol."""

from __future__ import annotations

import logging

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy.client.config.models import ServerEvent
from bt_joy.client.runtime.keep_alive import KeepAliveEvent, KeepAliveService
from bt_joy.client.runtime.ports import PacketTransport
from bt_joy.udp.protocol import (
    is_adapter_event,
    is_keepalive_response,
    pack_frame,
    unpack_adapter_event,
)


class UdpClientBackend:
    """Send mapped channels to a bt_joy server and process server responses."""

    def __init__(
        self,
        transport: PacketTransport,
        keepalive: KeepAliveService,
    ) -> None:
        self.transport = transport
        self.keepalive = keepalive

    def __enter__(self) -> "UdpClientBackend":
        self.transport.__enter__()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.transport.__exit__(*_exc)

    def send_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        self.transport.send(pack_frame(channels, sequence, timestamp_us))

    def tick(self, now: float, timestamp_us: int) -> list[KeepAliveEvent | ServerEvent]:
        events: list[KeepAliveEvent | ServerEvent] = []
        request = self.keepalive.next_request(now, timestamp_us)
        if request is not None:
            self.transport.send(request.packet)
            self.keepalive.record_sent(request, now)

        for packet in self.transport.receive_available():
            payload = packet.payload if hasattr(packet, "payload") else packet
            if is_keepalive_response(payload):
                event = self.keepalive.observe_response(payload, now)
                if event is not None:
                    events.append(event)
                continue
            if is_adapter_event(payload):
                try:
                    sequence, sent_at, name, event_payload = unpack_adapter_event(payload)
                except ValueError as exc:
                    _log("warning", "invalid server event packet: {}", exc)
                    continue
                events.append(ServerEvent(sequence, sent_at, name, event_payload))

        events.extend(self.keepalive.expire(now))
        return events


def _log(level: str, message: str, *args: object) -> None:
    try:
        logger.log(level.upper(), message, *args)
    except TypeError:
        getattr(logger, level)(message.replace("{}", "%s"), *args)
