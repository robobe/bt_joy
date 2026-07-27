"""Show command implementation for joystick input and channel mapping output."""

from __future__ import annotations

import time

from bt_joy.client.common.errors import CommandError
from bt_joy.client.config.models import ChannelConfig, CliOptions, ClientConfig, JoystickState
from bt_joy.client.input.joystick import JoystickOpenError, JoystickReadError, JoystickReader
from bt_joy.client.mapping import map_channels
from bt_joy.client.mapping.loader import MappingLoadError, MappingLoader

YELLOW = "\033[33m"
BOLD = "\033[1m"
CYAN = "\033[36m"
MAGENTA = "\033[35m"
RESET = "\033[0m"


def execute(_options: CliOptions, config: ClientConfig | None = None) -> None:
    """Read joystick input and print changed mapping snapshots."""

    if config is None:
        raise CommandError("show requires client config")
    try:
        channels = MappingLoader().load(config.mapping_path)
        with JoystickReader(
            config.device_path,
            expected_name=config.joystick_name,
        ) as reader:
            run_show_loop(reader, channels, config.poll_rate_hz)
    except KeyboardInterrupt:
        return
    except (JoystickOpenError, JoystickReadError, MappingLoadError, RuntimeError) as exc:
        raise CommandError(str(exc)) from exc


def run_show_loop(
    reader: JoystickReader,
    channels: tuple[ChannelConfig, ...],
    poll_rate_hz: float,
) -> None:
    """Poll reader forever and print snapshots when values change."""

    previous_state: JoystickState | None = None
    previous_channels: list[int] | None = None
    period = 1.0 / poll_rate_hz

    while True:
        state = _copy_state(reader.poll())
        mapped_channels = map_channels(state, channels)
        if previous_state is None or state != previous_state or mapped_channels != previous_channels:
            print(format_show_line(state, mapped_channels, channels, previous_state, previous_channels))
            previous_state = state
            previous_channels = mapped_channels
        time.sleep(period)


def format_show_line(
    state: JoystickState,
    mapped_channels: list[int],
    channels: tuple[ChannelConfig, ...],
    previous_state: JoystickState | None = None,
    previous_channels: list[int] | None = None,
) -> str:
    """Format joystick and mapping values with changed values highlighted."""

    joystick_parts = [
        _format_value(f"axes[{index}]", value, _previous_value(previous_state.axes, index) if previous_state else None)
        for index, value in enumerate(state.axes)
    ]
    joystick_parts.extend(
        _format_value(
            f"buttons[{index}]",
            value,
            _previous_value(previous_state.buttons, index) if previous_state else None,
        )
        for index, value in enumerate(state.buttons)
    )

    mapping_parts = []
    for index, value in enumerate(mapped_channels):
        name = channels[index].name if index < len(channels) else f"ch{index + 1}"
        previous = _previous_value(previous_channels, index) if previous_channels else None
        mapping_parts.append(_format_value(name, value, previous))

    joystick_prefix = f"{BOLD}{CYAN}joystick{RESET}"
    mapping_prefix = f"{BOLD}{MAGENTA}mapping{RESET}"
    return f"{joystick_prefix} {' '.join(joystick_parts)} \n {mapping_prefix} {' '.join(mapping_parts)}"


def _format_value(name: str, value: int, previous: int | None) -> str:
    text = f"{name}={value}"
    if previous is None or previous == value:
        return text
    return f"{YELLOW}{text}{RESET}"


def _previous_value(values: list[int], index: int) -> int | None:
    if index >= len(values):
        return None
    return values[index]


def _copy_state(state: JoystickState) -> JoystickState:
    return JoystickState(axes=list(state.axes), buttons=list(state.buttons))
