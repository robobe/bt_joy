"""Console notification plugin for the joystick client."""

from __future__ import annotations

from typing import Any

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    import logging

    logger = logging.getLogger(__name__)

from bt_joy.client.runtime.alerts import JoystickAlert


VERSION = "0.1.0"


class NotificationPublisher:
    """Publish runtime health alerts through the configured logger."""

    def __enter__(self) -> "NotificationPublisher":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "console"

    def version(self) -> str:
        return VERSION

    def setup(self, config: dict[str, Any]) -> None:
        pass

    def publish(self, event: JoystickAlert) -> None:
        level = "info"
        if event.active and event.severity == "warning":
            level = "warning"
        if event.active and event.severity == "error":
            level = "error"
        _log(level, "{}: {}", event.subject, event.message)


def register() -> type[NotificationPublisher]:
    return NotificationPublisher


def _log(level: str, message: str, *args: object) -> None:
    try:
        logger.log(level.upper(), message, *args)
    except TypeError:
        getattr(logger, level)(message.replace("{}", "%s"), *args)
