"""Load joystick channel mapping YAML into typed channel configs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jsonschema import ValidationError, validate
import yaml

from bt_joy.client.config.models import ChannelConfig

MAPPING_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "mapping.schema.json"
PRESET_CHANNEL_ORDER = {
    "AETR1234": ("roll", "pitch", "throttle", "yaw"),
    "TAER1234": ("throttle", "roll", "pitch", "yaw"),
    "RETA1234": ("yaw", "pitch", "throttle", "roll"),
}


class MappingLoadError(ValueError):
    """Raised when mapping YAML cannot be loaded or validated."""


class MappingLoader:
    """Load mapping YAML files."""

    def load(self, path: str | Path) -> tuple[ChannelConfig, ...]:
        mapping_path = Path(path).expanduser()
        try:
            with mapping_path.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except OSError as exc:
            raise MappingLoadError(f"failed to read mapping config {mapping_path}: {exc}") from exc
        except yaml.YAMLError as exc:
            raise MappingLoadError(f"failed to parse mapping config {mapping_path}: {exc}") from exc
        return parse_mapping(data)


def parse_mapping(data: Any) -> tuple[ChannelConfig, ...]:
    """Parse raw mapping YAML data into channel config objects."""

    if not isinstance(data, dict):
        raise MappingLoadError("mapping YAML must contain a mapping")
    _validate_schema(data)
    channels_data = data.get("channels", [])
    if not isinstance(channels_data, list):
        raise MappingLoadError("channels must be a list")
    channels = tuple(_parse_channel(index, item) for index, item in enumerate(channels_data))
    _validate_preset_order(str(data.get("joystick_mapping", "custom")), channels)
    return channels


def _validate_schema(data: dict[str, Any]) -> None:
    try:
        schema = _load_mapping_schema()
        validate(instance=data, schema=schema)
    except ValidationError as exc:
        location = ".".join(str(part) for part in exc.absolute_path)
        prefix = f"{location}: " if location else ""
        raise MappingLoadError(f"mapping schema validation failed: {prefix}{exc.message}") from exc


def _load_mapping_schema() -> dict[str, Any]:
    try:
        with MAPPING_SCHEMA_PATH.open("r", encoding="utf-8") as file:
            schema = yaml.safe_load(file)
    except OSError as exc:
        raise MappingLoadError(f"failed to read mapping schema {MAPPING_SCHEMA_PATH}: {exc}") from exc
    if not isinstance(schema, dict):
        raise MappingLoadError("mapping schema must contain a mapping")
    return schema


def _validate_preset_order(mapping_name: str, channels: tuple[ChannelConfig, ...]) -> None:
    if mapping_name == "custom":
        return
    expected = PRESET_CHANNEL_ORDER.get(mapping_name)
    if expected is None:
        raise MappingLoadError(f"unsupported joystick_mapping: {mapping_name}")
    if len(channels) < len(expected):
        raise MappingLoadError(
            f"joystick_mapping {mapping_name} requires at least {len(expected)} channels"
        )
    actual = tuple(channel.name.lower() for channel in channels[: len(expected)])
    if actual != expected:
        raise MappingLoadError(
            f"joystick_mapping {mapping_name} expects first channels: "
            f"[{', '.join(expected)}], got: [{', '.join(actual)}]"
        )


def _parse_channel(index: int, data: Any) -> ChannelConfig:
    if not isinstance(data, dict):
        raise MappingLoadError(f"channel {index} must be a mapping")

    source = str(data.get("source", "")).lower()
    if source not in {"axis", "button", "constant"}:
        raise MappingLoadError(f"channel {index} source must be axis, button, or constant")

    input_index = data.get("index")
    if source in {"axis", "button"} and input_index is None:
        raise MappingLoadError(f"channel {index} requires index")

    value = data.get("value")
    if source == "constant" and value is None:
        raise MappingLoadError(f"channel {index} requires value")

    return ChannelConfig(
        name=str(data.get("name", f"ch{index + 1}")),
        source=source,
        index=None if input_index is None else int(input_index),
        value=None if value is None else int(value),
        in_min=int(data.get("in_min", -32767)),
        in_max=int(data.get("in_max", 32767)),
        out_min=int(data.get("out_min", 1000)),
        out_max=int(data.get("out_max", 2000)),
        off=int(data.get("off", 1000)),
        on=int(data.get("on", 2000)),
        deadband=float(data.get("deadband", 0.0)),
        invert=bool(data.get("invert", False)),
    )
