"""YAML loading for standalone client config files and the packaged default."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

import yaml

from bt_joy.client.config.models import RawYamlConfig


DEFAULT_CONFIG_PACKAGE = "bt_joy.client"
DEFAULT_CONFIG_RESOURCE = "default.yaml"


class ConfigLoadError(ValueError):
    """Raised when raw client YAML cannot be loaded."""


class YamlConfigLoader:
    """Load raw client YAML from a filesystem path or the packaged default."""

    def load(self, config_path: Path | None) -> RawYamlConfig:
        if config_path is None:
            config_ref = resources.files(DEFAULT_CONFIG_PACKAGE).joinpath(DEFAULT_CONFIG_RESOURCE)
            with resources.as_file(config_ref) as resolved_path:
                return self._load_yaml_mapping(resolved_path)

        return self._load_yaml_mapping(self._resolve_config_path(config_path))

    def _resolve_config_path(self, path: Path) -> Path:
        expanded_path = path.expanduser()
        if expanded_path.is_absolute():
            return expanded_path.resolve()
        return (Path.cwd() / expanded_path).resolve()

    def _load_yaml_mapping(self, path: Path) -> RawYamlConfig:
        try:
            with path.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except OSError as exc:
            raise ConfigLoadError(f"failed to read client config {path}: {exc}") from exc
        except yaml.YAMLError as exc:
            raise ConfigLoadError(f"failed to parse client config {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigLoadError(f"client config must be a YAML mapping: {path}")
        return RawYamlConfig(data, path.resolve())


def load_yaml_config(config_path: Path | None) -> RawYamlConfig:
    """Load raw client YAML with the default loader."""

    return YamlConfigLoader().load(config_path)
