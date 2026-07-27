import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from bt_joy.server.example import embedded_server
from bt_joy.server.config.models import ServerConfig


class _Adapter:
    def __enter__(self):
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def startup_check(self) -> None:
        pass


class EmbeddedServerExampleTest(unittest.TestCase):
    def test_run_embedded_server_processes_until_host_stops_and_closes_transport(self) -> None:
        iterations = [True, True, False]
        idle = Mock()

        with patch.object(embedded_server, "YamlConfigLoader") as loader_class, patch.object(
            embedded_server,
            "ServerConfigBuilder",
        ) as builder_class, patch.object(
            embedded_server,
            "load_adapters",
            return_value=[_Adapter()],
        ) as load_adapters, patch.object(
            embedded_server,
            "CompositeServerAdapter",
        ) as composite_class, patch.object(
            embedded_server,
            "UdpPacketTransport",
        ) as transport_class, patch.object(
            embedded_server,
            "ServerApplication",
        ) as app_class:
            config = ServerConfig()
            loader_class.return_value.load.return_value = object()
            builder_class.return_value.build.return_value = config

            embedded_server.run_embedded_server(
                Path("server.yaml"),
                should_continue=lambda: iterations.pop(0),
                idle=idle,
            )

        loader_class.return_value.load.assert_called_once_with(Path("server.yaml"))
        load_adapters.assert_called_once_with(config)
        composite_class.return_value.startup_check.assert_called_once_with()
        self.assertEqual(app_class.return_value.process_once.call_count, 2)
        self.assertEqual(idle.call_count, 2)
        transport_class.return_value.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
