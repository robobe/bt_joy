"""Version command implementation that writes package version output."""

from __future__ import annotations

from bt_joy import __version__
from bt_joy.client.config.models import CliOptions, ClientConfig


def execute(_options: CliOptions, _config: ClientConfig | None = None) -> None:
    """Print the package version."""

    print(__version__)
