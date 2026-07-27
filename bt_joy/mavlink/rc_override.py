"""Pure RC_CHANNELS_OVERRIDE field conversion helpers."""

from __future__ import annotations

UINT16_MAX = 65535
RC_CHANNEL_RELEASE_EXTENDED = UINT16_MAX - 1
RC_CHANNEL_UNSET = 0
DEFAULT_CHANNEL_COUNT = 18
PWM_MIN = 1000
PWM_MAX = 2000


def build_rc_override_channels(
    channels: list[int],
    channel_count: int = DEFAULT_CHANNEL_COUNT,
    released_channels: set[int] | frozenset[int] | None = None,
) -> list[int]:
    """Return MAVLink RC override fields using 1-based release indexes."""

    if channel_count <= 0:
        raise ValueError("channel_count must be greater than zero")
    if channel_count > DEFAULT_CHANNEL_COUNT:
        raise ValueError("RC_CHANNELS_OVERRIDE supports at most 18 channels")

    released = set(released_channels or set())
    values: list[int] = []
    for index in range(1, channel_count + 1):
        if index in released:
            values.append(_release_value(index))
            continue
        if index <= len(channels):
            values.append(_clamp_pwm(channels[index - 1]))
            continue
        values.append(RC_CHANNEL_UNSET)
    return values


def _release_value(channel_index: int) -> int:
    if channel_index <= 8:
        return 0
    return RC_CHANNEL_RELEASE_EXTENDED


def _clamp_pwm(value: int) -> int:
    return max(PWM_MIN, min(PWM_MAX, int(value)))
