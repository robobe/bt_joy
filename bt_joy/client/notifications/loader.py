"""Load client notification publisher plugins from Python files."""

from __future__ import annotations

from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import inspect
from pathlib import Path
import re
import sys
from types import ModuleType

from bt_joy.client.config.models import ClientConfig, PluginConfig
from bt_joy.client.runtime.alerts import CompositeNotificationPublisher
from bt_joy.client.runtime.ports import NotificationPublisher


LOCAL_PLUGIN_DIR = Path(__file__).resolve().parents[1] / "plugins"
BUILTIN_PLUGINS = {
    "console": LOCAL_PLUGIN_DIR / "notification_console.py",
}


class NotificationPublisherLoadError(ValueError):
    """Raised when a configured notification publisher plugin cannot be loaded."""


def load_notification_publisher(config: ClientConfig) -> NotificationPublisher:
    """Load configured notification publisher plugins as one fan-out publisher."""

    publishers: list[NotificationPublisher] = []
    for plugin_config in config.notification_publisher:
        try:
            publishers.append(
                _load_plugin_from_file(
                    _resolve_plugin_path(plugin_config, config.config_path),
                    plugin_config.config,
                )
            )
        except NotificationPublisherLoadError:
            raise
        except (ImportError, TypeError, OSError) as exc:
            raise NotificationPublisherLoadError(str(exc)) from exc
        except Exception as exc:
            raise NotificationPublisherLoadError(
                f"failed to load notification publisher from {plugin_config.module}: {exc}"
            ) from exc
    return CompositeNotificationPublisher(tuple(publishers))


def _resolve_plugin_path(plugin_config: PluginConfig, config_path: Path | None) -> Path:
    module = plugin_config.module
    if module in BUILTIN_PLUGINS:
        return BUILTIN_PLUGINS[module]

    path = Path(module).expanduser()
    if path.suffix != ".py":
        raise NotificationPublisherLoadError(
            f"notification publisher plugin {module} must be a .py file path"
        )
    if not path.is_absolute() and config_path is not None:
        path = config_path.parent / path
    resolved_path = path.resolve()
    if not resolved_path.is_file():
        raise NotificationPublisherLoadError(
            f"failed to load notification publisher from {module}: file not found"
        )
    return resolved_path


def _load_plugin_from_file(path: Path, config: dict[str, object]) -> NotificationPublisher:
    module = _load_module_from_path(path)
    register = getattr(module, "register", None)
    if not callable(register):
        raise TypeError("plugin module must define a callable register()")

    signature = inspect.signature(register)
    required_parameters = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.default is inspect.Parameter.empty
        and parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    ]
    if required_parameters:
        raise TypeError("plugin register() must not require parameters")

    plugin_class = register()
    if not inspect.isclass(plugin_class):
        raise TypeError("plugin register() must return a plugin class")

    try:
        publisher = plugin_class()
    except TypeError as exc:
        raise TypeError("plugin class must be constructible without arguments") from exc

    if not isinstance(publisher, NotificationPublisher):
        raise TypeError("plugin does not match NotificationPublisher protocol")

    publisher.setup(config)
    return publisher


def _load_module_from_path(path: Path) -> ModuleType:
    resolved_path = path.resolve()
    module_name = _module_name_from_path(resolved_path)
    spec = spec_from_file_location(module_name, resolved_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load plugin: {resolved_path}")

    module = module_from_spec(spec)
    previous_module = sys.modules.get(module_name)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        if previous_module is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = previous_module
        raise
    return module


def _module_name_from_path(path: Path) -> str:
    safe_stem = re.sub(r"\W+", "_", path.stem).strip("_") or "plugin"
    path_hash = sha256(str(path).encode("utf-8")).hexdigest()[:12]
    return f"_bt_joy_notification_plugin_{safe_stem}_{path_hash}"
