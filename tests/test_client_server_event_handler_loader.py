import contextlib
import io
import tempfile
import textwrap
import unittest
from pathlib import Path

from bt_joy.client.config.models import ClientConfig, PluginConfig
from bt_joy.client.server_events.loader import (
    ServerEventHandlerLoadError,
    load_server_event_handler,
)


class ServerEventHandlerLoaderTest(unittest.TestCase):
    def _config(
        self,
        module: str,
        plugin_config: dict[str, object] | None = None,
    ) -> ClientConfig:
        return ClientConfig(
            device_path="/dev/input/js0",
            mapping_path="mapping.yaml",
            poll_rate_hz=50.0,
            server_host="127.0.0.1",
            server_port=9000,
            keep_alive_rate_hz=1.0,
            keep_alive_timeout_sec=1.0,
            server_event_handler=PluginConfig(module=module, config=plugin_config or {}),
        )

    def test_stdout_alias_loads_default_handler(self) -> None:
        handler = load_server_event_handler(self._config("server_events_stdout"))

        self.assertEqual(handler.name(), "server_events_stdout")
        self.assertEqual(handler.version(), "0.1.0")

    def test_stdout_handler_prints_stable_event_line(self) -> None:
        handler = load_server_event_handler(self._config("server_events_stdout"))
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            handler.handle_event(1, 123, "mock_status", {"ticks": 1, "severity": "info"})

        self.assertEqual(
            output.getvalue(),
            'server_event seq=1 timestamp_us=123 name=mock_status payload={"severity":"info","ticks":1}\n',
        )

    def test_loads_plugin_from_file_and_calls_setup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "server_events_custom.py"
            plugin_path.write_text(
                textwrap.dedent(
                    """
                    class CustomPlugin:
                        def setup(self, config):
                            self.config = config

                        def __enter__(self):
                            return self

                        def __exit__(self, *_exc):
                            pass

                        def name(self):
                            return self.config["name"]

                        def version(self):
                            return "1.2.3"

                        def handle_event(self, sequence, timestamp_us, name, payload):
                            pass

                    def register():
                        return CustomPlugin
                    """
                ),
                encoding="utf-8",
            )

            handler = load_server_event_handler(
                self._config(str(plugin_path), {"name": "custom_handler"})
            )

        self.assertEqual(handler.name(), "custom_handler")
        self.assertEqual(handler.version(), "1.2.3")

    def test_load_rejects_missing_register(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "missing_register.py"
            plugin_path.write_text("VALUE = 1\n", encoding="utf-8")

            with self.assertRaisesRegex(ServerEventHandlerLoadError, "register"):
                load_server_event_handler(self._config(str(plugin_path)))

    def test_load_rejects_register_with_required_parameters(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "bad_register_signature.py"
            plugin_path.write_text(
                "def register(config):\n    return object\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ServerEventHandlerLoadError, "must not require parameters"):
                load_server_event_handler(self._config(str(plugin_path)))

    def test_load_rejects_non_class_register_return(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "bad_register_return.py"
            plugin_path.write_text(
                "def register():\n    return object()\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ServerEventHandlerLoadError, "must return a plugin class"):
                load_server_event_handler(self._config(str(plugin_path)))

    def test_load_rejects_protocol_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "bad_protocol.py"
            plugin_path.write_text(
                textwrap.dedent(
                    """
                    class BadPlugin:
                        def setup(self, config):
                            pass

                    def register():
                        return BadPlugin
                    """
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ServerEventHandlerLoadError, "PluginHandler protocol"):
                load_server_event_handler(self._config(str(plugin_path)))

    def test_load_rejects_non_python_file_path(self) -> None:
        with self.assertRaisesRegex(ServerEventHandlerLoadError, "must be a .py file path"):
            load_server_event_handler(self._config("/tmp/plugin.txt"))


if __name__ == "__main__":
    unittest.main()
