"""Alert events and notification publishers for client runtime health."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bt_joy.client.runtime.ports import NotificationPublisher

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    import logging

    logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JoystickAlert:
    subject: str
    severity: str
    message: str
    active: bool
    client_time_sec: float
    details: dict[str, Any] = field(default_factory=dict)


class InMemoryNotificationPublisher:
    """Collect notification events for tests and diagnostics."""

    def __init__(self) -> None:
        self.events: list[JoystickAlert] = []

    def __enter__(self) -> "InMemoryNotificationPublisher":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "in_memory"

    def version(self) -> str:
        return "0.1.0"

    def setup(self, config: dict[str, Any]) -> None:
        pass

    def publish(self, event: JoystickAlert) -> None:
        self.events.append(event)


class CompositeNotificationPublisher:
    """Fan out notification events to multiple publishers."""

    def __init__(self, publishers: tuple[NotificationPublisher, ...]) -> None:
        self.publishers = publishers

    def __enter__(self) -> "CompositeNotificationPublisher":
        entered: list[NotificationPublisher] = []
        try:
            for publisher in self.publishers:
                publisher.__enter__()
                entered.append(publisher)
        except Exception:
            for publisher in reversed(entered):
                publisher.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc: object) -> None:
        for publisher in reversed(self.publishers):
            try:
                publisher.__exit__(*exc)
            except Exception as close_error:
                _log("warning", "notification publisher {} close failed: {}", publisher.name(), close_error)

    def name(self) -> str:
        return ",".join(publisher.name() for publisher in self.publishers)

    def version(self) -> str:
        return "0.1.0"

    def setup(self, config: dict[str, Any]) -> None:
        pass

    def publish(self, event: JoystickAlert) -> None:
        for publisher in self.publishers:
            try:
                publisher.publish(event)
            except Exception as exc:
                _log("warning", "notification publisher {} failed: {}", publisher.name(), exc)


class JoystickAlertMonitor:
    """Publish alert transitions without repeating already active states."""

    def __init__(self, publisher: NotificationPublisher) -> None:
        self.publisher = publisher
        self._active: set[str] = set()

    def disconnected(self, now: float, message: str) -> None:
        self._activate("joystick.disconnected", "error", message, now)

    def connected(self, now: float) -> None:
        self._clear("joystick.disconnected", "joystick input recovered", now)

    def no_server(
        self,
        now: float,
        sequence: int | None = None,
        message: str | None = None,
    ) -> None:
        alert_message = message or f"keepalive seq={sequence} timed out"
        details = {"sequence": sequence} if sequence is not None else {}
        self._activate(
            "joystick.no_server",
            "error",
            alert_message,
            now,
            details,
        )

    def server_healthy(self, now: float) -> None:
        self._clear("joystick.no_server", "keepalive response received", now)

    def high_latency(self, now: float, sequence: int, latency_ms: float) -> None:
        self._activate(
            "joystick.high_latency",
            "warning",
            f"keepalive seq={sequence} high latency {latency_ms:.1f} ms",
            now,
            {"sequence": sequence, "latency_ms": latency_ms},
        )

    def latency_healthy(self, now: float) -> None:
        self._clear("joystick.high_latency", "keepalive latency recovered", now)

    def _activate(
        self,
        subject: str,
        severity: str,
        message: str,
        now: float,
        details: dict[str, Any] | None = None,
    ) -> None:
        if subject in self._active:
            return
        self._active.add(subject)
        self.publisher.publish(
            JoystickAlert(subject, severity, message, True, now, details or {})
        )

    def _clear(self, subject: str, message: str, now: float) -> None:
        if subject not in self._active:
            return
        self._active.remove(subject)
        self.publisher.publish(JoystickAlert(subject, "info", message, False, now, {}))


def _log(level: str, message: str, *args: object) -> None:
    try:
        logger.log(level.upper(), message, *args)
    except TypeError:
        getattr(logger, level)(message.replace("{}", "%s"), *args)
