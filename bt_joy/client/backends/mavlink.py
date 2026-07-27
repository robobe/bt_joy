"""Client backend for direct MAVLink RC_CHANNELS_OVERRIDE output."""

from __future__ import annotations

from collections.abc import Callable
import inspect
import logging
from typing import Any

from bt_joy.mavlink.dialect import configure_mavlink2_dialect
from bt_joy.mavlink.heartbeat import HeartbeatScheduler
from bt_joy.mavlink.models import MavlinkClientConfig
from bt_joy.mavlink.rc_override import build_rc_override_channels
from bt_joy.client.runtime.keep_alive import KeepAliveEvent

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)


class MavlinkDependencyError(RuntimeError):
    """Raised when the optional pymavlink dependency is unavailable."""


class MavlinkClientBackend:
    """Send mapped channels directly to a MAVLink endpoint."""

    def __init__(
        self,
        config: MavlinkClientConfig,
        connection_factory: Callable[[MavlinkClientConfig], object] | None = None,
    ) -> None:
        self.config = config
        self.connection_factory = connection_factory or _default_connection_factory
        self.heartbeat = HeartbeatScheduler(config.heartbeat_rate_hz)
        self._connection: object | None = None
        self._warned_channel_limit = False
        self._monitor_started_at: float | None = None
        self._last_server_heartbeat_at: float | None = None
        self._server_timed_out = False

    def __enter__(self) -> "MavlinkClientBackend":
        self._connection = self.connection_factory(self.config)
        return self

    def __exit__(self, *_exc: object) -> None:
        connection = self._connection
        self._connection = None
        close = getattr(connection, "close", None)
        if callable(close):
            close()

    def send_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        _ = (sequence, timestamp_us)
        connection = self._require_connection()
        fields = build_rc_override_channels(channels, self.config.channel_count)
        send = connection.mav.rc_channels_override_send  # type: ignore[attr-defined]
        supported_channel_count = _rc_override_channel_count(
            send,
            self.config.channel_count,
        )
        if len(channels) > supported_channel_count and not self._warned_channel_limit:
            _log(
                "warning",
                "pymavlink RC_CHANNELS_OVERRIDE sender supports {} channels; "
                "dropping channels above {}. Use a MAVLink 2 dialect for all 18 channels.",
                supported_channel_count,
                supported_channel_count,
            )
            self._warned_channel_limit = True

        send(
            self.config.target_system,
            self.config.target_component,
            *fields[:supported_channel_count],
        )

    def tick(self, now: float, timestamp_us: int) -> list[KeepAliveEvent]:
        _ = timestamp_us
        if self._monitor_started_at is None:
            self._monitor_started_at = now
        events = self._receive_server_heartbeats(now)
        self._send_heartbeat(now)
        timeout_event = self._expire_server_heartbeat(now)
        if timeout_event is not None:
            events.append(timeout_event)
        return events

    def _send_heartbeat(self, now: float) -> None:
        if not self.heartbeat.due(now):
            return
        connection = self._require_connection()
        mavlink = _mavlink_constants(connection)
        connection.mav.heartbeat_send(  # type: ignore[attr-defined]
            getattr(mavlink, "MAV_TYPE_GCS", 6),
            getattr(mavlink, "MAV_AUTOPILOT_INVALID", 8),
            0,
            0,
            getattr(mavlink, "MAV_STATE_ACTIVE", 4),
        )

    def _receive_server_heartbeats(self, now: float) -> list[KeepAliveEvent]:
        connection = self._require_connection()
        recv_match = getattr(connection, "recv_match", None)
        if not callable(recv_match):
            return []

        events: list[KeepAliveEvent] = []
        while True:
            message = recv_match(type=["HEARTBEAT"], blocking=False)
            if message is None:
                return events
            if not self._is_configured_server_heartbeat(message):
                continue
            first_server_heartbeat = self._last_server_heartbeat_at is None
            self._last_server_heartbeat_at = now
            if first_server_heartbeat or self._server_timed_out:
                self._server_timed_out = False
                events.append(KeepAliveEvent(kind="healthy"))

    def _expire_server_heartbeat(self, now: float) -> KeepAliveEvent | None:
        if self._server_timed_out:
            return None
        reference_time = self._last_server_heartbeat_at
        if reference_time is None:
            reference_time = self._monitor_started_at
        if reference_time is None:
            return None
        if now - reference_time < self.config.server_heartbeat_timeout_s:
            return None
        self._server_timed_out = True
        return KeepAliveEvent(kind="timeout", message="mavlink server heartbeat timed out")

    def _is_configured_server_heartbeat(self, message: object) -> bool:
        return (
            _source_system(message) == self.config.server_heartbeat_source_system
            and _source_component(message) == self.config.server_heartbeat_source_component
        )

    def _require_connection(self) -> Any:
        if self._connection is None:
            raise RuntimeError("MavlinkClientBackend is not open")
        return self._connection


def _default_connection_factory(config: MavlinkClientConfig) -> object:
    try:
        from pymavlink import mavutil
    except ModuleNotFoundError as exc:
        raise MavlinkDependencyError(
            "MAVLink backend requires optional dependency; install bt-joy[mavlink]"
        ) from exc

    configure_mavlink2_dialect(mavutil, "common")
    return mavutil.mavlink_connection(
        config.connection,
        source_system=config.source_system,
        source_component=config.source_component,
        dialect="common",
    )


def _mavlink_constants(connection: object) -> object:
    mav = getattr(connection, "mav", None)
    return getattr(mav, "mavlink", mav)


def _source_system(message: object) -> int:
    get_src_system = getattr(message, "get_srcSystem", None)
    if callable(get_src_system):
        return int(get_src_system())
    return int(getattr(message, "source_system", 0))


def _source_component(message: object) -> int:
    get_src_component = getattr(message, "get_srcComponent", None)
    if callable(get_src_component):
        return int(get_src_component())
    return int(getattr(message, "source_component", 0))


def _rc_override_channel_count(send_method: Callable[..., object], configured_count: int) -> int:
    try:
        signature = inspect.signature(send_method)
    except (TypeError, ValueError):
        return min(configured_count, 8)

    parameters = list(signature.parameters.values())
    if any(parameter.kind == inspect.Parameter.VAR_POSITIONAL for parameter in parameters):
        return configured_count

    channel_parameters = [
        parameter
        for parameter in parameters
        if parameter.name.startswith("chan") and parameter.name.endswith("_raw")
    ]
    if channel_parameters:
        return min(configured_count, len(channel_parameters))
    return min(configured_count, 8)


def _log(level: str, message: str, *args: object) -> None:
    try:
        logger.log(level.upper(), message, *args)
    except TypeError:
        getattr(logger, level)(message.replace("{}", "%s"), *args)
