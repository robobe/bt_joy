"""Load configured server output adapters for the redesigned server."""

from __future__ import annotations

from hashlib import sha256
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import os
import sys
from types import ModuleType

from bt_joy.server.config.models import ServerConfig
from bt_joy.server.runtime.ports import AdapterEvent, ServerOutputAdapter


LOCAL_ADAPTER_PREFIX = "bt_joy.server.adapters."
REQUIRED_METHODS = (
    "__enter__",
    "__exit__",
    "name",
    "version",
    "startup_check",
    "write_channels",
    "enter_failsafe",
    "exit_failsafe",
    "tick",
    "drain_events",
)


class AdapterLoadError(ValueError):
    """Raised when configured server adapters cannot be loaded."""


class CompositeServerAdapter:
    """Fan out server callbacks to one or more loaded adapters."""

    def __init__(self, adapters: list[ServerOutputAdapter]) -> None:
        self.adapters = adapters

    def __enter__(self) -> "CompositeServerAdapter":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "composite"

    def version(self) -> str:
        return "0.1.0"

    def startup_check(self) -> None:
        for adapter in self.adapters:
            adapter.startup_check()

    def write_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        for adapter in self.adapters:
            adapter.write_channels(list(channels), sequence, timestamp_us)

    def enter_failsafe(self, reason: str) -> None:
        for adapter in self.adapters:
            adapter.enter_failsafe(reason)

    def exit_failsafe(self) -> None:
        for adapter in self.adapters:
            adapter.exit_failsafe()

    def tick(self) -> None:
        for adapter in self.adapters:
            adapter.tick()

    def drain_events(self) -> list[AdapterEvent]:
        events: list[AdapterEvent] = []
        for adapter in self.adapters:
            events.extend(adapter.drain_events())
        return events


def load_adapters(config: ServerConfig) -> list[ServerOutputAdapter]:
    """Load configured server adapters."""

    adapters: list[ServerOutputAdapter] = []
    for adapter_key, adapter_config in config.adapters.items():
        module_name = adapter_config.module
        if module_name == "mock":
            module_name = f"{LOCAL_ADAPTER_PREFIX}mock"
        if module_name == "zmq":
            module_name = f"{LOCAL_ADAPTER_PREFIX}zmq"
        try:
            module = _load_adapter_module(adapter_key, module_name)
        except AdapterLoadError:
            raise
        except ImportError as exc:
            raise AdapterLoadError(
                f"failed to load adapter {adapter_key} from {module_name}: {exc}"
            ) from exc
        factory = getattr(module, "create_adapter", None)
        if factory is None:
            raise AdapterLoadError(
                f"adapter {adapter_key} module {module_name} must define create_adapter"
            )
        try:
            adapter = factory(adapter_config.config)
        except Exception as exc:
            raise AdapterLoadError(
                f"failed to create adapter {adapter_key} from {module_name}: {exc}"
            ) from exc
        _validate_adapter(adapter_key, adapter)
        adapters.append(adapter)
    if not adapters:
        raise AdapterLoadError("at least one adapter must be configured")
    return adapters


def _load_adapter_module(adapter_key: str, module_name: str) -> ModuleType:
    if _is_file_path_module(module_name):
        return _load_module_from_path(adapter_key, module_name)
    return import_module(module_name)


def _is_file_path_module(module_name: str) -> bool:
    return (
        module_name.endswith(".py")
        or os.sep in module_name
        or (os.altsep is not None and os.altsep in module_name)
    )


def _load_module_from_path(adapter_key: str, module_path: str) -> ModuleType:
    path = Path(module_path).expanduser()
    if path.suffix != ".py":
        raise AdapterLoadError(
            f"adapter {adapter_key} path {module_path} must be a .py file"
        )
    resolved_path = path.resolve()
    if not resolved_path.is_file():
        raise AdapterLoadError(
            f"failed to load adapter {adapter_key} from {module_path}: file not found"
        )
    module_name = _module_name_for_path(resolved_path)
    spec = spec_from_file_location(module_name, resolved_path)
    if spec is None or spec.loader is None:
        raise AdapterLoadError(
            f"failed to load adapter {adapter_key} from {module_path}: invalid module spec"
        )
    module = module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(module_name, None)
        raise AdapterLoadError(
            f"failed to load adapter {adapter_key} from {module_path}: {exc}"
        ) from exc
    return module


def _module_name_for_path(path: Path) -> str:
    digest = sha256(str(path).encode("utf-8")).hexdigest()
    return f"_bt_joy_server_adapter_{digest}"


def _validate_adapter(adapter_key: str, adapter: object) -> None:
    missing = [name for name in REQUIRED_METHODS if not callable(getattr(adapter, name, None))]
    if missing:
        raise AdapterLoadError(
            f"adapter {adapter_key} missing required methods: {', '.join(missing)}"
        )
