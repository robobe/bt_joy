"""Run command implementation that wires joystick input to UDP runtime sending."""

from __future__ import annotations

import logging

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy import __version__
from bt_joy.client.backends.loader import BackendLoadError, create_client_backend
from bt_joy.client.backends.mavlink import MavlinkDependencyError
from bt_joy.client.common.errors import CommandError
from bt_joy.client.config.models import CliOptions, ClientConfig
from bt_joy.client.input.joystick import JoystickOpenError, JoystickReader
from bt_joy.client.mapping.loader import MappingLoadError, MappingLoader
from bt_joy.client.notifications.loader import (
    NotificationPublisherLoadError,
    load_notification_publisher,
)
from bt_joy.client.runtime.alerts import JoystickAlertMonitor
from bt_joy.client.runtime.app import ClientApplication
from bt_joy.client.runtime.clock import SystemClock
from bt_joy.client.runtime.ports import NotificationPublisher
from bt_joy.client.server_events.loader import (
    ServerEventHandlerLoadError,
    load_server_event_handler,
)


def execute(_options: CliOptions, config: ClientConfig | None = None) -> None:
    """Start the joystick sender runtime."""

    if config is None:
        raise CommandError("run requires client config")

    try:
        channels = MappingLoader().load(config.mapping_path)
        notification_publisher = load_notification_publisher(config)
        server_event_handler = load_server_event_handler(config)
        backend = create_client_backend(config)
        app = ClientApplication(
            config=config,
            channels=channels,
            joystick_factory=lambda: JoystickReader(
                config.device_path,
                expected_name=config.joystick_name,
            ),
            backend=backend,
            alerts=JoystickAlertMonitor(notification_publisher),
            server_event_handler=server_event_handler,
            clock=SystemClock(),
        )
        log_startup_banner(config, notification_publisher)
        with notification_publisher, server_event_handler:
            app.run()
    except KeyboardInterrupt:
        return
    except (
        MappingLoadError,
        NotificationPublisherLoadError,
        ServerEventHandlerLoadError,
        BackendLoadError,
        MavlinkDependencyError,
        JoystickOpenError,
        OSError,
        RuntimeError,
        ValueError,
    ) as exc:
        raise CommandError(str(exc)) from exc


def log_startup_banner(
    config: ClientConfig,
    notification_publisher: NotificationPublisher,
) -> None:
    """Log the client startup banner."""

    logger.info(
        "\n-------------------------\n"
        "client version: {}\n"
        f"backend: {config.backend.type}\n"
        "server address: {}\n"
        "server port: {}\n"
        "notification plugins: {}\n"
        "server event plugin: {}\n"
        "------------------------",
        __version__,
        config.server_host,
        config.server_port,
        notification_publisher.name(),
        config.server_event_handler.module,
    )
