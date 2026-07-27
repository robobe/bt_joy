"""Stdout server-event plugin for the joystick client."""

from __future__ import annotations

import json
from typing import Any


VERSION = "0.1.0"


class PluginHandler:
    """Print decoded server adapter events to stdout."""

    def __enter__(self) -> "PluginHandler":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "server_events_stdout"

    def version(self) -> str:
        return VERSION

    def setup(self, config: dict[str, Any]) -> None:
        pass

    def handle_event(
        self,
        sequence: int,
        timestamp_us: int,
        name: str,
        payload: dict[str, Any],
    ) -> None:
        payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True)
        print(
            f"server_event seq={sequence} timestamp_us={timestamp_us} "
            f"name={name} payload={payload_json}"
        )


def register() -> type[PluginHandler]:
    return PluginHandler
