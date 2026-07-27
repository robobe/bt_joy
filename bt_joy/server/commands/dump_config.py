"""Dump-config command implementation for validated effective server config."""

from __future__ import annotations

from bt_joy.server.common.errors import CommandError
from bt_joy.server.config.builder import dump_server_config
from bt_joy.server.config.models import CliOptions, ServerConfig


def execute(_options: CliOptions, config: ServerConfig | None = None) -> None:
    """Print validated server configuration as YAML."""

    if config is None:
        raise CommandError("dump_config requires server config")
    print(dump_server_config(config), end="")
