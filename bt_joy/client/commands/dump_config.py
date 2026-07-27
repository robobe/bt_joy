"""Dump-config command implementation for validated effective client config."""

from __future__ import annotations

from bt_joy.client.common.errors import CommandError
from bt_joy.client.config.builder import dump_client_config
from bt_joy.client.config.models import CliOptions, ClientConfig


def execute(_options: CliOptions, config: ClientConfig | None = None) -> None:
    """Print validated client configuration as YAML."""

    if config is None:
        raise CommandError("dump_config requires client config")
    print(dump_client_config(config), end="")
