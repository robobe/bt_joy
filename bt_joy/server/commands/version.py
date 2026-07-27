"""Version command implementation that writes package version output."""

from __future__ import annotations

from bt_joy import __version__
from bt_joy.server.config.models import CliOptions, ServerConfig


def execute(_options: CliOptions, _config: ServerConfig | None = None) -> None:
    """Print the package version."""

    print(__version__)
