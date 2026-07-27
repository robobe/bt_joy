"""notify2 desktop notification plugin for the joystick client."""

from __future__ import annotations

from typing import Any

import notify2

from bt_joy.client.runtime.alerts import JoystickAlert


VERSION = "0.1.0"
DEFAULT_APP_NAME = "bt-joy"
DEFAULT_TIMEOUT_MS = 5000
DEFAULT_ICONS = {
    "error": "dialog-error",
    "warning": "dialog-warning",
    "info": "dialog-information",
}


class NotificationPublisher:
    """Publish runtime health alerts as desktop notifications with notify2."""

    def __init__(self) -> None:
        self.app_name = DEFAULT_APP_NAME
        self.timeout_ms = DEFAULT_TIMEOUT_MS
        self.title: str | None = None
        self.icon_by_severity = dict(DEFAULT_ICONS)

    def __enter__(self) -> "NotificationPublisher":
        notify2.init(self.app_name)
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "notify2"

    def version(self) -> str:
        return VERSION

    def setup(self, config: dict[str, Any]) -> None:
        self.app_name = str(config.get("app_name", DEFAULT_APP_NAME))
        self.timeout_ms = int(config.get("timeout_ms", DEFAULT_TIMEOUT_MS))

        title = config.get("title")
        self.title = None if title is None else str(title)

        icons = config.get("icon_by_severity", {})
        if isinstance(icons, dict):
            self.icon_by_severity.update(
                {str(severity): str(icon) for severity, icon in icons.items()}
            )

    def publish(self, event: JoystickAlert) -> None:
        notification = notify2.Notification(
            self.title or event.subject,
            event.message,
            self.icon_by_severity.get(event.severity, DEFAULT_ICONS["info"]),
        )
        notification.set_urgency(_urgency_for(event.severity))
        notification.set_timeout(self.timeout_ms)
        notification.show()


def register() -> type[NotificationPublisher]:
    return NotificationPublisher


def _urgency_for(severity: str) -> int:
    if severity == "error":
        return notify2.URGENCY_CRITICAL
    if severity == "warning":
        return notify2.URGENCY_NORMAL
    return notify2.URGENCY_LOW
