"""Run command implementation for the redesigned UDP server."""

from __future__ import annotations

import logging
from contextlib import ExitStack

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy import __version__
from bt_joy.server.adapters.loader import (
    AdapterLoadError,
    CompositeServerAdapter,
    load_adapters,
)
from bt_joy.server.common.errors import CommandError
from bt_joy.server.config.models import CliOptions, ServerConfig
from bt_joy.server.runtime.app import ServerApplication
from bt_joy.server.runtime.clock import SystemClock
from bt_joy.server.runtime.transport import UdpPacketTransport


def execute(_options: CliOptions, config: ServerConfig | None = None) -> None:
    """Start the UDP server runtime with loaded local adapters."""

    if config is None:
        raise CommandError("run requires server config")

    try:
        adapters = load_adapters(config)
        with ExitStack() as stack:
            opened_adapters = [stack.enter_context(adapter) for adapter in adapters]
            composite_adapter = CompositeServerAdapter(opened_adapters)
            try:
                composite_adapter.startup_check()
            except Exception as exc:
                raise CommandError(f"adapter startup_check failed: {exc}") from exc
            transport = UdpPacketTransport(
                config.server.bind_host,
                config.server.bind_port,
                config.server.receive_timeout_s,
            )
            app = ServerApplication(
                config=config,
                transport=transport,
                adapter=composite_adapter,
                clock=SystemClock(),
            )
            log_startup_banner(config, opened_adapters)
            app.run()
    except (AdapterLoadError, OSError) as exc:
        raise CommandError(str(exc)) from exc


def log_startup_banner(config: ServerConfig, adapters: list[object]) -> None:
    """Log the server startup banner."""

    adapter_lines = "\n".join(
        f"        - {adapter.name()} {adapter.version()}" for adapter in adapters
    )
    if not adapter_lines:
        adapter_lines = "        - none"
    logger.info(
        "\n-------------------------\n"
        "server version: {}\n"
        "listen address: {}\n"
        "listen port: {}\n"
        "loaded adapters:\n"
        "{}\n"
        "------------------------",
        __version__,
        config.server.bind_host,
        config.server.bind_port,
        adapter_lines,
    )
