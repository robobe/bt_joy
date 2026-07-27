"""Create client output backends from validated configuration."""

from __future__ import annotations

from typing import Any

from bt_joy.client.backends.mavlink import MavlinkClientBackend
from bt_joy.client.backends.udp import UdpClientBackend
from bt_joy.client.config.models import BackendConfig, ClientConfig
from bt_joy.client.runtime.keep_alive import KeepAliveService
from bt_joy.client.runtime.ports import ClientBackend
from bt_joy.mavlink.models import MavlinkClientConfig
from bt_joy.udp.transport import UdpTransport


class BackendLoadError(ValueError):
    """Raised when the configured client backend cannot be created."""


def create_client_backend(config: ClientConfig) -> ClientBackend:
    backend = config.backend
    backend_type = backend.type.lower()
    if backend_type == "udp":
        return _create_udp_backend(config, backend)
    if backend_type == "mavlink":
        return MavlinkClientBackend(_build_mavlink_config(config, backend.config))
    raise BackendLoadError(f"unsupported client backend: {backend.type}")


def _create_udp_backend(config: ClientConfig, backend: BackendConfig) -> UdpClientBackend:
    values = backend.config
    host = str(values.get("server_host", config.server_host))
    port = int(values.get("server_port", config.server_port))
    keepalive = KeepAliveService(
        rate_hz=config.keep_alive_rate_hz,
        timeout_sec=config.keep_alive_timeout_sec,
        high_latency_threshold_ms=config.high_latency_threshold_ms,
    )
    return UdpClientBackend(UdpTransport(host, port), keepalive)


def _build_mavlink_config(config: ClientConfig, values: dict[str, Any]) -> MavlinkClientConfig:
    return MavlinkClientConfig(
        connection=_required_str(values, "connection"),
        source_system=_optional_int(values, "source_system", 255),
        source_component=_optional_int(values, "source_component", 0),
        target_system=_optional_int(values, "target_system", 1),
        target_component=_optional_int(values, "target_component", 1),
        server_heartbeat_source_system=_optional_int(
            values,
            "server_heartbeat_source_system",
            1,
        ),
        server_heartbeat_source_component=_optional_int(
            values,
            "server_heartbeat_source_component",
            0,
        ),
        heartbeat_rate_hz=_optional_positive_float(values, "heartbeat_rate_hz", 1.0),
        server_heartbeat_timeout_s=_optional_positive_float(
            values,
            "server_heartbeat_timeout_s",
            config.keep_alive_timeout_sec,
        ),
        channel_count=_optional_int(values, "channel_count", 18),
    )


def _required_str(values: dict[str, Any], key: str) -> str:
    value = values.get(key)
    if value is None or str(value) == "":
        raise BackendLoadError(f"backend.config.{key} is required")
    return str(value)


def _optional_int(values: dict[str, Any], key: str, default: int) -> int:
    try:
        value = int(values.get(key, default))
    except (TypeError, ValueError) as exc:
        raise BackendLoadError(f"backend.config.{key} must be an integer") from exc
    if value < 0:
        raise BackendLoadError(f"backend.config.{key} must be greater than or equal to zero")
    return value


def _optional_positive_float(values: dict[str, Any], key: str, default: float) -> float:
    try:
        value = float(values.get(key, default))
    except (TypeError, ValueError) as exc:
        raise BackendLoadError(f"backend.config.{key} must be a number") from exc
    if value <= 0:
        raise BackendLoadError(f"backend.config.{key} must be greater than zero")
    return value
