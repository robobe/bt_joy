"""Example for embedding the joystick server runtime in another process.
uv run server/example/embedded_server.py examples/server.yaml
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
import logging
from pathlib import Path
import sys
import time

from bt_joy.server.adapters.loader import CompositeServerAdapter, load_adapters
from bt_joy.server.config.builder import ServerConfigBuilder
from bt_joy.server.config.loader import YamlConfigLoader
from bt_joy.server.config.models import CliOptions, CommandName
from bt_joy.server.runtime.app import ServerApplication
from bt_joy.server.runtime.clock import SystemClock
from bt_joy.server.runtime.transport import UdpPacketTransport

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)


def run_embedded_server(
    config_path: Path,
    should_continue: Callable[[], bool],
    idle: Callable[[], None] | None = None,
) -> None:
    """Run one server instance inside a host-owned loop."""

    raw_config = YamlConfigLoader().load(config_path)
    config = ServerConfigBuilder().build(raw_config, CliOptions(command=CommandName.RUN))
    adapters = load_adapters(config)
    transport: UdpPacketTransport | None = None

    with ExitStack() as stack:
        opened_adapters = [stack.enter_context(adapter) for adapter in adapters]
        adapter = CompositeServerAdapter(opened_adapters)
        adapter.startup_check()

        transport = UdpPacketTransport(
            config.server.bind_host,
            config.server.bind_port,
            config.server.receive_timeout_s,
        )
        app = ServerApplication(
            config=config,
            transport=transport,
            adapter=adapter,
            clock=SystemClock(),
        )

        try:
            while should_continue():
                app.process_once()
                if idle is not None:
                    idle()
        finally:
            transport.close()


def _configure_logging() -> None:
    remove = getattr(logger, "remove", None)
    if callable(remove):
        remove()

    add = getattr(logger, "add", None)
    if callable(add):
        add(sys.stderr, level="INFO")  # DEBUG, INFO, WARNING, ERROR, CRITICAL


def main() -> None:
    """Run the embedded server example until interrupted."""

    _configure_logging()

    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m bt_joy.server.example.embedded_server <server.yaml>")

    running = True

    def should_continue() -> bool:
        return running

    def idle() -> None:
        time.sleep(0.001)

    try:
        run_embedded_server(Path(sys.argv[1]), should_continue, idle)
    except KeyboardInterrupt:
        running = False


if __name__ == "__main__":
    main()
