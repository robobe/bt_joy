import unittest
from unittest.mock import patch

from bt_joy.client.backends.loader import BackendLoadError, create_client_backend
from bt_joy.client.backends.mavlink import MavlinkClientBackend, MavlinkDependencyError
from bt_joy.client.backends.udp import UdpClientBackend
from bt_joy.client.config.models import BackendConfig, ClientConfig


def _config(backend: BackendConfig) -> ClientConfig:
    return ClientConfig(
        device_path="/dev/input/js0",
        mapping_path="mapping.yaml",
        poll_rate_hz=50.0,
        server_host="127.0.0.1",
        server_port=9000,
        keep_alive_rate_hz=1.0,
        keep_alive_timeout_sec=1.0,
        backend=backend,
    )


class ClientBackendLoaderTest(unittest.TestCase):
    def test_creates_udp_backend(self) -> None:
        backend = create_client_backend(
            _config(BackendConfig("udp", {"server_host": "127.0.0.1", "server_port": 9000}))
        )

        self.assertIsInstance(backend, UdpClientBackend)

    def test_creates_mavlink_backend(self) -> None:
        backend = create_client_backend(
            _config(BackendConfig("mavlink", {"connection": "udpout:127.0.0.1:14550"}))
        )

        self.assertIsInstance(backend, MavlinkClientBackend)

    def test_mavlink_backend_uses_top_level_keepalive_timeout(self) -> None:
        config = _config(BackendConfig("mavlink", {"connection": "udpout:127.0.0.1:14550"}))
        config = ClientConfig(
            device_path=config.device_path,
            mapping_path=config.mapping_path,
            poll_rate_hz=config.poll_rate_hz,
            server_host=config.server_host,
            server_port=config.server_port,
            keep_alive_rate_hz=config.keep_alive_rate_hz,
            keep_alive_timeout_sec=2.5,
            backend=config.backend,
        )

        backend = create_client_backend(config)

        self.assertIsInstance(backend, MavlinkClientBackend)
        self.assertEqual(backend.config.server_heartbeat_timeout_s, 2.5)

    def test_rejects_unknown_backend(self) -> None:
        with self.assertRaisesRegex(BackendLoadError, "unsupported"):
            create_client_backend(_config(BackendConfig("bad", {})))

    def test_mavlink_backend_reports_missing_optional_dependency(self) -> None:
        backend = create_client_backend(
            _config(BackendConfig("mavlink", {"connection": "udpout:127.0.0.1:14550"}))
        )

        with patch.dict("sys.modules", {"pymavlink": None}):
            with self.assertRaisesRegex(MavlinkDependencyError, "bt-joy\\[mavlink\\]"):
                backend.__enter__()


if __name__ == "__main__":
    unittest.main()
