"""Raw joystick test command for printing changed axes and buttons."""

from __future__ import annotations

import time

from bt_joy.client.common.errors import CommandError
from bt_joy.client.config.models import CliOptions, ClientConfig, JoystickState
from bt_joy.client.input.joystick import JoystickOpenError, JoystickReadError, JoystickReader

DEFAULT_DEVICE_PATH = "/dev/input/js0"
POLL_RATE_HZ = 50.0

YELLOW = "\033[33m"
BOLD = "\033[1m"
CYAN = "\033[36m"
MAGENTA = "\033[35m"
RESET = "\033[0m"


def execute(options: CliOptions, _config: ClientConfig | None = None) -> None:
    """Read raw joystick input and print changed snapshots."""

    device_path = options.device_path or DEFAULT_DEVICE_PATH
    try:
        with JoystickReader(device_path) as reader:
            run_jtest_loop(reader, POLL_RATE_HZ)
    except KeyboardInterrupt:
        return
    except (JoystickOpenError, JoystickReadError, RuntimeError) as exc:
        raise CommandError(str(exc)) from exc


def run_jtest_loop(reader: JoystickReader, poll_rate_hz: float) -> None:
    """Poll reader forever and print raw joystick snapshots when values change."""

    previous_state: JoystickState | None = None
    period = 1.0 / poll_rate_hz

    while True:
        state = _copy_state(reader.poll())
        if previous_state is None or state != previous_state:
            print(format_jtest_lines(state, previous_state))
            previous_state = state
        time.sleep(period)


def format_jtest_lines(
    state: JoystickState,
    previous_state: JoystickState | None = None,
) -> str:
    """Format axes and buttons with changed values highlighted."""

    axis_parts = [
        _format_value(
            f"[{index}]",
            value,
            _previous_value(previous_state.axes, index) if previous_state else None,
        )
        for index, value in enumerate(state.axes)
    ]
    button_parts = [
        _format_value(
            f"[{index}]",
            value,
            _previous_value(previous_state.buttons, index) if previous_state else None,
        )
        for index, value in enumerate(state.buttons)
    ]

    axes_prefix = f"{BOLD}{CYAN}axes{RESET}"
    buttons_prefix = f"{BOLD}{MAGENTA}buttons{RESET}"
    return f"{axes_prefix} {' '.join(axis_parts)}\n{buttons_prefix} {' '.join(button_parts)}"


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
