"""Thin command wrapper for printing MAVLink listener events."""

from __future__ import annotations

from bt_joy.server.common.errors import CommandError
from bt_joy.server.config.models import CliOptions, MavlinkListenerConfig, ServerConfig
from bt_joy.server.mavlink.listener import MavlinkServerDependencyError, MavlinkServerListener
from bt_joy.server.mavlink.models import (
    CommunicationResumedEvent,
    MavlinkServerConfig,
    NoCommunicationEvent,
    RcChannelsOverrideEvent,
)


def execute(_options: CliOptions, config: ServerConfig | None = None) -> None:
    """Run the MAVLink listener and print received events."""

    if config is None:
        raise CommandError("run_mavlink requires server config")

    try:
        listener = MavlinkServerListener(
            config=_to_mavlink_server_config(config.mavlink_listener),
            on_rc_channels_override=print_rc_channels_override,
            on_no_communication=print_no_communication,
            on_communication_resumed=print_communication_resumed,
        )
        listener.run_forever()
    except (MavlinkServerDependencyError, OSError, RuntimeError, ValueError) as exc:
        raise CommandError(str(exc)) from exc


def print_rc_channels_override(event: RcChannelsOverrideEvent) -> None:
    """Print one received RC override event."""

    print(
        f"rc channels={event.channels} "
        f"target={event.target_system}:{event.target_component} "
        f"source={event.source_system}:{event.source_component}"
    )


def print_no_communication(event: NoCommunicationEvent) -> None:
    """Print one MAVLink communication timeout event."""

    print(
        "mavlink communication timeout "
        f"stage={event.stage.value} "
        f"last_seen_at={event.last_seen_at} "
        f"timeout_s={event.timeout_s} "
        f"detected_at={event.detected_at}"
    )


def print_communication_resumed(event: CommunicationResumedEvent) -> None:
    """Print one MAVLink communication resume event."""

    print(
        "mavlink communication resumed "
        f"previous_stage={event.previous_stage.value} "
        f"last_seen_at={event.last_seen_at} "
        f"resumed_at={event.resumed_at}"
    )


def _to_mavlink_server_config(config: MavlinkListenerConfig) -> MavlinkServerConfig:
    return MavlinkServerConfig(
        connection=config.connection,
        source_system=config.source_system,
        source_component=config.source_component,
        heartbeat_rate_hz=config.heartbeat_rate_hz,
        communication_timeout_stage1_s=config.communication_timeout_stage1_s,
        communication_timeout_stage2_s=config.communication_timeout_stage2_s,
        receive_timeout_s=config.receive_timeout_s,
        channel_count=config.channel_count,
    )
