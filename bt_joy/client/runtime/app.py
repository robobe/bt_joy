"""Testable joystick client run loop for packet sending and health checks."""

from __future__ import annotations

from collections.abc import Callable

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    import logging

    logger = logging.getLogger(__name__)

from bt_joy.client.backends.udp import UdpClientBackend
from bt_joy.client.config.models import ChannelConfig, ClientConfig, JoystickState, ServerEvent
from bt_joy.client.input.joystick import JoystickOpenError, JoystickReadError
from bt_joy.client.mapping import map_channels
from bt_joy.client.runtime.alerts import JoystickAlertMonitor
from bt_joy.client.runtime.keep_alive import KeepAliveEvent, KeepAliveService
from bt_joy.client.runtime.ports import (
    ClientBackend,
    Clock,
    JoystickInput,
    PacketTransport,
    PluginHandler,
)

MAX_SEQUENCE = 0xFFFFFFFF


class ClientApplication:
    """Run the joystick polling, UDP sending, and keep alive loop."""

    def __init__(
        self,
        config: ClientConfig,
        channels: tuple[ChannelConfig, ...],
        joystick_factory: Callable[[], JoystickInput],
        alerts: JoystickAlertMonitor,
        server_event_handler: PluginHandler,
        clock: Clock,
        backend: ClientBackend | None = None,
        transport: PacketTransport | None = None,
        keepalive: KeepAliveService | None = None,
    ) -> None:
        self.config = config
        self.channels = channels
        self.joystick_factory = joystick_factory
        if backend is None:
            if transport is None or keepalive is None:
                raise ValueError("backend is required")
            backend = UdpClientBackend(transport, keepalive)
        self.backend = backend
        self.alerts = alerts
        self.server_event_handler = server_event_handler
        self.clock = clock
        self.frame_sequence = 0
        self.poll_period = 1.0 / config.poll_rate_hz

    def run(self) -> None:
        """Run until interrupted, retrying joystick failures."""

        with self.backend:
            while True:
                try:
                    with self.joystick_factory() as joystick:
                        self.alerts.connected(self.clock.monotonic())
                        self._run_connected(joystick)
                except KeyboardInterrupt:
                    return
                except (JoystickOpenError, JoystickReadError, OSError, RuntimeError) as exc:
                    now = self.clock.monotonic()
                    self.alerts.disconnected(now, str(exc))
                    self._process_backend(now)
                    self.clock.sleep(self.poll_period)

    def _run_connected(self, joystick: JoystickInput) -> None:
        while True:
            now = self.clock.monotonic()
            self.run_once(joystick, now)
            self.clock.sleep(self.poll_period)

    def run_once(self, joystick: JoystickInput, now: float | None = None) -> None:
        """Execute one poll/send/keepalive iteration."""

        current_time = self.clock.monotonic() if now is None else now
        state = _read_state(joystick)
        channel_values = map_channels(state, self.channels)
        timestamp_us = self.clock.timestamp_us()
        try:
            self.backend.send_channels(channel_values, self.frame_sequence, timestamp_us)
        except OSError as exc:
            _log("error", "joystick frame seq={} send failed: {}", self.frame_sequence, exc)
        else:
            self.frame_sequence = (self.frame_sequence + 1) & MAX_SEQUENCE
        self._process_backend(current_time)

    def _process_backend(self, now: float) -> None:
        timestamp_us = self.clock.timestamp_us()
        try:
            events = self.backend.tick(now, timestamp_us)
        except OSError as exc:
            _log("error", "backend tick failed: {}", exc)
            return

        for event in events:
            if isinstance(event, KeepAliveEvent):
                self._handle_keepalive_event(event, now)
                continue
            if isinstance(event, ServerEvent):
                self._handle_server_event(event)

    def _handle_server_event(self, event: ServerEvent) -> None:
        self.server_event_handler.handle_event(
            event.sequence,
            event.timestamp_us,
            event.name,
            event.payload,
        )

    def _handle_keepalive_event(self, event: KeepAliveEvent, now: float) -> None:
        if event.kind == "healthy":
            _log("debug", "keepalive seq={} rtt={} ms", event.sequence, event.latency_ms)
            self.alerts.server_healthy(now)
            self.alerts.latency_healthy(now)
        elif event.kind == "high_latency":
            _log("warning", "keepalive seq={} high latency {} ms", event.sequence, event.latency_ms)
            self.alerts.server_healthy(now)
            self.alerts.high_latency(now, event.sequence or 0, event.latency_ms or 0.0)
        elif event.kind == "timeout":
            message = event.message or f"keepalive seq={event.sequence} timed out"
            _log("error", "{}", message)
            self.alerts.no_server(now, event.sequence, message)
        elif event.kind == "malformed":
            _log("warning", "invalid keepalive response: {}", event.message)
        elif event.kind in {"unexpected", "mismatch"}:
            _log("warning", "dropped {} keepalive response seq={}", event.kind, event.sequence)


def _read_state(joystick: JoystickInput) -> JoystickState:
    if hasattr(joystick, "poll"):
        return joystick.poll()  # type: ignore[no-any-return, attr-defined]
    return joystick.read_state()


def _log(level: str, message: str, *args: object) -> None:
    try:
        logger.log(level.upper(), message, *args)
    except TypeError:
        getattr(logger, level)(message.replace("{}", "%s"), *args)
