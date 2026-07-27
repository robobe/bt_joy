"""Preserved calibration logic pending migration to the new adapter boundary."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Callable

import yaml

from bt_joy.client.config.models import ClientConfig, JoystickState
from bt_joy.client.input.joystick import JoystickReader

CHANNEL_ORDER = ("roll", "pitch", "throttle", "yaw", "arm", "aux2")
DEADBAND_CHANNELS = {"roll", "pitch", "yaw"}
DEFAULT_DEADBAND = 100
EXTRA_CONTROL_START = 3
EXTRA_CONSTANT_MIN = 1000
EXTRA_CONSTANT_MAX = 2000
AXIS_CHANGE_THRESHOLD = 1000
DEFAULT_OUTPUT_DIR = Path("output/joy")
DEFAULT_CONFIG_PREFIX = "default"
BANNER_COLOR = "\033[96m"
BANNER_RESET = "\033[0m"
CONFIG_PREFIX_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
DEFAULT_AXIS_COUNT = 7
DEFAULT_BUTTON_COUNT = 16


class CalibrationError(RuntimeError):
    """Raised when a joystick movement cannot be mapped to one input."""


def run_calibration(
    joy_config: ClientConfig,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    input_func: Callable[[str], str] = input,
    print_func: Callable[[str], None] = print,
) -> tuple[Path, Path]:
    """Run interactive calibration and write client/mapping YAML files."""

    with JoystickReader(
        joy_config.device_path,
        axis_count=DEFAULT_AXIS_COUNT,
        button_count=DEFAULT_BUTTON_COUNT,
    ) as reader:
        joystick_name = (reader.name or "").strip()
        config_prefix = _prompt_config_prefix(input_func, print_func)
        mapping_config_name = f"{config_prefix}_mapping.yaml"
        channels = []
        for channel_name in CHANNEL_ORDER:
            channels.append(_calibrate_control(reader, channel_name, input_func, print_func))
        _prompt_extra_controls(reader, channels, input_func, print_func)

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    mapping_path = output_path / mapping_config_name
    client_path = output_path / f"{config_prefix}.yaml"
    mapping_path.write_text(_dump_mapping_yaml(channels), encoding="utf-8")
    client_path.write_text(
        _dump_client_yaml(joy_config, joystick_name or None, mapping_config_name),
        encoding="utf-8",
    )
    return client_path, mapping_path


def _capture_state(
    reader: JoystickReader,
    prompt: str,
    input_func: Callable[[str], str],
) -> JoystickState:
    input_func(f"{prompt}: ")
    state = reader.poll()
    return JoystickState(axes=list(state.axes), buttons=list(state.buttons))


def _calibrate_control(
    reader: JoystickReader,
    channel_name: str,
    input_func: Callable[[str], str],
    print_func: Callable[[str], None],
) -> dict[str, object]:
    while True:
        print_func(_channel_banner(channel_name))
        min_state = _capture_state(
            reader,
            f"Put {channel_name} in minimum position, then press Enter",
            input_func,
        )
        max_state = _capture_state(
            reader,
            f"Put {channel_name} in maximum position, then press Enter",
            input_func,
        )
        try:
            return _build_channel(channel_name, min_state, max_state)
        except CalibrationError as exc:
            print_func(f"{exc}. Please retry {channel_name}.")


def _prompt_extra_controls(
    reader: JoystickReader,
    channels: list[dict[str, object]],
    input_func: Callable[[str], str],
    print_func: Callable[[str], None],
) -> None:
    aux_number = EXTRA_CONTROL_START
    while True:
        default_name = f"aux{aux_number}"
        name = _prompt_extra_control_name(default_name, input_func)
        if name is None:
            return
        control_type = _prompt_extra_control_type(input_func, print_func)
        if control_type == "constant":
            channels.append(_build_constant_channel(name, input_func, print_func))
        else:
            channels.append(_calibrate_control(reader, name, input_func, print_func))
        aux_number += 1


def _prompt_extra_control_name(
    default_name: str,
    input_func: Callable[[str], str],
) -> str | None:
    raw_name = input_func(
        f"Enter control name [{default_name.upper()}], or q to finish: "
    ).strip()
    if raw_name.casefold() == "q":
        return None
    if raw_name == "":
        return default_name
    return raw_name


def _prompt_extra_control_type(
    input_func: Callable[[str], str],
    print_func: Callable[[str], None],
) -> str:
    while True:
        control_type = input_func("Control type [1=control, 2=constant]: ").strip().casefold()
        if control_type in {"1", "control"}:
            return "control"
        if control_type in {"2", "constant"}:
            return "constant"
        print_func("Invalid control type. Use 1 for control or 2 for constant.")


def _build_constant_channel(
    name: str,
    input_func: Callable[[str], str],
    print_func: Callable[[str], None],
) -> dict[str, object]:
    while True:
        raw_value = input_func("Enter constant value [1000-2000]: ").strip()
        try:
            value = int(raw_value)
        except ValueError:
            print_func("Invalid constant value. Use an integer from 1000 to 2000.")
            continue
        if EXTRA_CONSTANT_MIN <= value <= EXTRA_CONSTANT_MAX:
            return {"name": name, "source": "constant", "value": value}
        print_func("Invalid constant value. Use an integer from 1000 to 2000.")


def _build_channel(name: str, min_state: JoystickState, max_state: JoystickState) -> dict[str, object]:
    detected = detect_changed_input(min_state, max_state)
    if detected[0] == "axis":
        channel: dict[str, object] = {
            "name": name,
            "source": "axis",
            "index": detected[1],
            "in_min": detected[2],
            "in_max": detected[3],
            "out_min": 1000,
            "out_max": 2000,
        }
        if name in DEADBAND_CHANNELS:
            channel["deadband"] = DEFAULT_DEADBAND
        return channel

    return {
        "name": name,
        "source": "button",
        "index": detected[1],
        "off": 1000,
        "on": 2000,
    }


def detect_changed_input(min_state: JoystickState, max_state: JoystickState) -> tuple:
    """Return the single changed input as axis/button mapping data."""

    axis_changes = _axis_changes(min_state.axes, max_state.axes)
    if axis_changes:
        largest_delta = max(change[1] for change in axis_changes)
        if largest_delta >= AXIS_CHANGE_THRESHOLD:
            largest = [change for change in axis_changes if change[1] == largest_delta]
            if len(largest) == 1:
                index = largest[0][0]
                return ("axis", index, _read(min_state.axes, index), _read(max_state.axes, index))
            raise CalibrationError("multiple axis inputs changed by the same amount")

    changed_buttons = _changed_buttons(min_state.buttons, max_state.buttons)
    if len(changed_buttons) == 1:
        return ("button", changed_buttons[0])
    if len(changed_buttons) > 1:
        raise CalibrationError("multiple button inputs changed")
    raise CalibrationError("no joystick input changed enough")


def _axis_changes(min_axes: list[int], max_axes: list[int]) -> list[tuple[int, int]]:
    axis_count = max(len(min_axes), len(max_axes))
    return [
        (index, abs(_read(max_axes, index) - _read(min_axes, index)))
        for index in range(axis_count)
        if _read(max_axes, index) != _read(min_axes, index)
    ]


def _changed_buttons(min_buttons: list[int], max_buttons: list[int]) -> list[int]:
    button_count = max(len(min_buttons), len(max_buttons))
    return [
        index
        for index in range(button_count)
        if _read(min_buttons, index) != _read(max_buttons, index)
    ]


def _read(values: list[int], index: int) -> int:
    if index >= len(values):
        return 0
    return values[index]


def _prompt_config_prefix(
    input_func: Callable[[str], str],
    print_func: Callable[[str], None],
) -> str:
    while True:
        config_prefix = input_func("Enter config file name: ").strip()
        if is_valid_config_prefix(config_prefix):
            return config_prefix
        print_func(
            "Invalid config file name. Use only letters, numbers, dot, underscore, or hyphen."
        )


def is_valid_config_prefix(config_prefix: str) -> bool:
    return bool(CONFIG_PREFIX_PATTERN.fullmatch(config_prefix))


def _channel_banner(channel_name: str) -> str:
    title = f"Calibrating {channel_name}"
    line = "=" * (len(title) + 4)
    return f"\n{BANNER_COLOR}{line}\n  {title}\n{line}{BANNER_RESET}"


def _dump_mapping_yaml(channels: list[dict[str, object]]) -> str:
    return yaml.safe_dump({"channels": channels}, sort_keys=False)


def _dump_client_yaml(
    joy_config: ClientConfig,
    joystick_name: str | None,
    mapping_config_name: str,
) -> str:
    data = {
        "device_path": joy_config.device_path,
        "joystick_name": joystick_name,
        "mapping_path": mapping_config_name,
        "poll_rate_hz": joy_config.poll_rate_hz,
        "server_host": joy_config.server_host,
        "server_port": joy_config.server_port,
        "keep_alive_rate_hz": joy_config.keep_alive_rate_hz,
        "keep_alive_timeout_sec": joy_config.keep_alive_timeout_sec,
        "high_latency_threshold_ms": joy_config.high_latency_threshold_ms,
        "notification_publisher": [
            {"module": publisher.module, "config": publisher.config}
            for publisher in joy_config.notification_publisher
        ],
        "log_level": joy_config.log_level,
    }
    return yaml.safe_dump(data, sort_keys=False)
