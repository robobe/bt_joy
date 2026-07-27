"""Importable MAVLink listener for RC override and client liveness events."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any, Protocol

from bt_joy.mavlink.dialect import configure_mavlink2_dialect
from bt_joy.mavlink.heartbeat import HeartbeatScheduler
from bt_joy.server.mavlink.models import (
    CommunicationResumedEvent,
    CommunicationTimeoutStage,
    MavlinkServerConfig,
    NoCommunicationEvent,
    RcChannelsOverrideEvent,
)

MAVLINK_MESSAGE_TYPES = ("RC_CHANNELS_OVERRIDE", "HEARTBEAT")


class MavlinkServerDependencyError(RuntimeError):
    """Raised when the optional pymavlink dependency is unavailable."""


class Clock(Protocol):
    def monotonic(self) -> float:
        ...


class SystemClock:
    """Runtime clock backed by Python time functions."""

    def monotonic(self) -> float:
        return time.monotonic()


class MavlinkServerListener:
    """Listen for MAVLink RC override messages and communication timeouts."""

    def __init__(
        self,
        config: MavlinkServerConfig | None = None,
        on_rc_channels_override: Callable[[RcChannelsOverrideEvent], None] | None = None,
        on_no_communication: Callable[[NoCommunicationEvent], None] | None = None,
        on_communication_resumed: Callable[[CommunicationResumedEvent], None] | None = None,
        connection_factory: Callable[[MavlinkServerConfig], object] | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.config = config or MavlinkServerConfig()
        _validate_config(self.config)
        self.on_rc_channels_override = on_rc_channels_override or _ignore_rc_event
        self.on_no_communication = on_no_communication or _ignore_timeout_event
        self.on_communication_resumed = on_communication_resumed or _ignore_resume_event
        self.connection_factory = connection_factory or _default_connection_factory
        self.clock = clock or SystemClock()
        self.heartbeat = HeartbeatScheduler(self.config.heartbeat_rate_hz)
        self._connection: object | None = None
        self._running = False
        self._client_seen = False
        self._timeout_stage: CommunicationTimeoutStage | None = None
        self._last_seen_at: float | None = None

    def __enter__(self) -> "MavlinkServerListener":
        self.open()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def open(self) -> None:
        if self._connection is not None:
            return
        self._connection = self.connection_factory(self.config)

    def close(self) -> None:
        connection = self._connection
        self._connection = None
        close = getattr(connection, "close", None)
        if callable(close):
            close()

    def stop(self) -> None:
        self._running = False

    def run_forever(self) -> None:
        """Run the blocking receive loop until stopped or interrupted."""

        self.open()
        self._running = True
        try:
            while self._running:
                self.process_once()
        except KeyboardInterrupt:
            self._running = False
        finally:
            self.close()

    def process_once(self) -> None:
        """Process one receive timeout interval."""

        message = self._receive_message()
        now = self.clock.monotonic()
        if message is not None:
            self._handle_message(message, now)
        self._send_heartbeat_if_due(now)
        self._evaluate_timeout(now)

    def _receive_message(self) -> object | None:
        connection = self._require_connection()
        return connection.recv_match(  # type: ignore[attr-defined]
            type=list(MAVLINK_MESSAGE_TYPES),
            blocking=True,
            timeout=self.config.receive_timeout_s,
        )

    def _handle_message(self, message: object, now: float) -> None:
        message_type = _message_type(message)
        if message_type not in MAVLINK_MESSAGE_TYPES:
            return

        self._client_seen = True
        if message_type == "HEARTBEAT":
            return

        previous_stage = self._timeout_stage
        previous_last_seen_at = self._last_seen_at
        self._last_seen_at = now
        self._timeout_stage = None

        if previous_stage is not None:
            self.on_communication_resumed(
                CommunicationResumedEvent(
                    last_seen_at=previous_last_seen_at,
                    resumed_at=now,
                    previous_stage=previous_stage,
                )
            )

        self.on_rc_channels_override(self._build_rc_event(message, now))

    def _build_rc_event(self, message: object, now: float) -> RcChannelsOverrideEvent:
        channels = tuple(
            int(getattr(message, f"chan{index}_raw", 0))
            for index in range(1, self.config.channel_count + 1)
        )
        return RcChannelsOverrideEvent(
            channels=channels,
            target_system=int(getattr(message, "target_system", 0)),
            target_component=int(getattr(message, "target_component", 0)),
            source_system=_source_system(message),
            source_component=_source_component(message),
            received_at=now,
        )

    def _send_heartbeat_if_due(self, now: float) -> None:
        if not self._client_seen or not self.heartbeat.due(now):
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

    def _evaluate_timeout(self, now: float) -> None:
        if self._last_seen_at is None:
            return
        elapsed_s = now - self._last_seen_at
        if (
            elapsed_s >= self.config.communication_timeout_stage1_s
            and self._timeout_stage is None
        ):
            self._fire_timeout(
                stage=CommunicationTimeoutStage.STAGE1,
                timeout_s=self.config.communication_timeout_stage1_s,
                now=now,
            )
            return
        if (
            elapsed_s >= self.config.communication_timeout_stage2_s
            and self._timeout_stage == CommunicationTimeoutStage.STAGE1
        ):
            self._fire_timeout(
                stage=CommunicationTimeoutStage.STAGE2,
                timeout_s=self.config.communication_timeout_stage2_s,
                now=now,
            )

    def _fire_timeout(
        self,
        stage: CommunicationTimeoutStage,
        timeout_s: float,
        now: float,
    ) -> None:
        self._timeout_stage = stage
        self.on_no_communication(
            NoCommunicationEvent(
                last_seen_at=self._last_seen_at,
                timeout_s=timeout_s,
                detected_at=now,
                stage=stage,
            )
        )

    def _require_connection(self) -> Any:
        if self._connection is None:
            raise RuntimeError("MavlinkServerListener is not open")
        return self._connection


def _default_connection_factory(config: MavlinkServerConfig) -> object:
    try:
        from pymavlink import mavutil
    except ModuleNotFoundError as exc:
        raise MavlinkServerDependencyError(
            "MAVLink server listener requires optional dependency; install bt-joy[mavlink]"
        ) from exc

    configure_mavlink2_dialect(mavutil, "common")
    return mavutil.mavlink_connection(
        config.connection,
        source_system=config.source_system,
        source_component=config.source_component,
        dialect="common",
    )


def _validate_config(config: MavlinkServerConfig) -> None:
    if config.connection == "":
        raise ValueError("connection must be a non-empty string")
    if config.heartbeat_rate_hz <= 0:
        raise ValueError("heartbeat_rate_hz must be greater than zero")
    if config.communication_timeout_stage1_s <= 0:
        raise ValueError("communication_timeout_stage1_s must be greater than zero")
    if config.communication_timeout_stage2_s <= 0:
        raise ValueError("communication_timeout_stage2_s must be greater than zero")
    if config.communication_timeout_stage2_s <= config.communication_timeout_stage1_s:
        raise ValueError("communication_timeout_stage2_s must be greater than stage1")
    if config.receive_timeout_s <= 0:
        raise ValueError("receive_timeout_s must be greater than zero")
    if config.channel_count <= 0 or config.channel_count > 18:
        raise ValueError("channel_count must be between 1 and 18")


def _message_type(message: object) -> str:
    get_type = getattr(message, "get_type", None)
    if callable(get_type):
        return str(get_type())
    return str(getattr(message, "type", ""))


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


def _mavlink_constants(connection: object) -> object:
    mav = getattr(connection, "mav", None)
    return getattr(mav, "mavlink", mav)


def _ignore_rc_event(_event: RcChannelsOverrideEvent) -> None:
    pass


def _ignore_timeout_event(_event: NoCommunicationEvent) -> None:
    pass


def _ignore_resume_event(_event: CommunicationResumedEvent) -> None:
    pass
