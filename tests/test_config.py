import unittest
import tempfile
from contextlib import contextmanager
import os
from pathlib import Path

from bt_joy.client.config.builder import ClientConfigBuilder, ConfigValidationError
from bt_joy.client.config.loader import ConfigLoadError, YamlConfigLoader
from bt_joy.client.config.models import CliOptions, PluginConfig, RawYamlConfig


class ConfigTest(unittest.TestCase):
    def test_client_yaml_loader_returns_raw_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text("device_path: /dev/input/js0\n", encoding="utf-8")

            raw_config = YamlConfigLoader().load(config_path)

        self.assertIsInstance(raw_config, RawYamlConfig)
        self.assertEqual(raw_config.values["device_path"], "/dev/input/js0")
        self.assertEqual(raw_config.source_path, config_path.resolve())

    def test_client_yaml_loader_resolves_relative_path_from_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base_path = Path(temp_dir)
            config_path = base_path / "configs" / "client.yaml"
            config_path.parent.mkdir()
            config_path.write_text("device_path: /dev/input/js0\n", encoding="utf-8")

            with _working_directory(base_path):
                raw_config = YamlConfigLoader().load(Path("configs/client.yaml"))

        self.assertEqual(raw_config.source_path, config_path.resolve())

    def test_client_yaml_loader_missing_relative_path_reports_resolved_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base_path = Path(temp_dir)
            expected_path = (base_path / "missing" / "client.yaml").resolve()

            with _working_directory(base_path), self.assertRaises(ConfigLoadError) as error:
                YamlConfigLoader().load(Path("missing/client.yaml"))

        self.assertIn(str(expected_path), str(error.exception))

    def test_client_yaml_loader_without_path_loads_packaged_default(self) -> None:
        raw_config = YamlConfigLoader().load(None)

        self.assertIsInstance(raw_config, RawYamlConfig)
        self.assertEqual(raw_config.values["mapping_path"], "default_mapping.yaml")
        self.assertIsNotNone(raw_config.source_path)
        self.assertTrue(raw_config.source_path.is_absolute())

    def test_client_yaml_loader_rejects_non_mapping_yaml(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text("- not\n- a\n- mapping\n", encoding="utf-8")

            with self.assertRaises(ConfigLoadError):
                YamlConfigLoader().load(config_path)

    def test_config_loader_has_no_click_dependency(self) -> None:
        import bt_joy.client.config.loader as config_loader

        self.assertNotIn("click", config_loader.__dict__)

    def test_client_config_builder_applies_cli_overrides(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
                "server_host": "127.0.0.1",
                "server_port": 9000,
                "keep_alive_rate_hz": 1,
                "keep_alive_timeout_sec": 1,
                "log_level": "DEBUG",
            }
        )
        options = CliOptions(
            command="run",
            log_level="ERROR",
            device_path="/dev/input/js-test",
            poll_rate_hz=25,
            keep_alive_rate_hz=2,
            keep_alive_timeout_sec=0.5,
        )

        config = ClientConfigBuilder().build(raw_config, options)

        self.assertEqual(config.device_path, "/dev/input/js-test")
        self.assertEqual(config.poll_rate_hz, 25.0)
        self.assertEqual(config.keep_alive_rate_hz, 2.0)
        self.assertEqual(config.keep_alive_timeout_sec, 0.5)
        self.assertEqual(config.log_level, "ERROR")

    def test_client_config_builder_defaults_to_mavlink_backend(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
            }
        )

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.backend.type, "mavlink")
        self.assertEqual(config.backend.config["connection"], "udpout:127.0.0.1:14550")
        self.assertEqual(config.backend.config["channel_count"], 18)
        self.assertEqual(config.backend.config["server_heartbeat_source_system"], 254)
        self.assertEqual(config.backend.config["server_heartbeat_source_component"], 0)

    def test_client_config_builder_parses_explicit_mavlink_backend(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
                "backend": {
                    "type": "mavlink",
                    "config": {
                        "connection": "udpout:192.168.1.20:14550",
                        "target_system": 2,
                        "target_component": 3,
                        "server_heartbeat_source_system": 4,
                        "server_heartbeat_source_component": 5,
                    },
                },
            }
        )

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.backend.type, "mavlink")
        self.assertEqual(config.backend.config["connection"], "udpout:192.168.1.20:14550")
        self.assertEqual(config.backend.config["target_system"], 2)
        self.assertEqual(config.backend.config["target_component"], 3)
        self.assertEqual(config.backend.config["server_heartbeat_source_system"], 4)
        self.assertEqual(config.backend.config["server_heartbeat_source_component"], 5)

    def test_client_config_builder_parses_explicit_udp_backend(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
                "backend": {
                    "type": "udp",
                    "config": {
                        "server_host": "192.168.1.30",
                        "server_port": 9002,
                    },
                },
            }
        )

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.backend.type, "udp")
        self.assertEqual(config.backend.config["server_host"], "192.168.1.30")
        self.assertEqual(config.backend.config["server_port"], 9002)

    def test_client_config_builder_rejects_invalid_backend_type(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
                "backend": {"type": "serial", "config": {}},
            }
        )

        with self.assertRaisesRegex(ConfigValidationError, "backend.type"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_rejects_invalid_mavlink_channel_count(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
                "backend": {
                    "type": "mavlink",
                    "config": {
                        "connection": "udpout:127.0.0.1:14550",
                        "channel_count": 19,
                    },
                },
            }
        )

        with self.assertRaisesRegex(ConfigValidationError, "channel_count"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_reads_yaml_log_level(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
                "server_host": "127.0.0.1",
                "server_port": 9000,
                "keep_alive_rate_hz": 1,
                "keep_alive_timeout_sec": 1,
                "log_level": "debug",
            }
        )

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.log_level, "DEBUG")

    def test_client_config_builder_rejects_invalid_log_level(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 50,
                "server_host": "127.0.0.1",
                "server_port": 9000,
                "keep_alive_rate_hz": 1,
                "keep_alive_timeout_sec": 1,
                "log_level": "verbose",
            }
        )

        with self.assertRaisesRegex(ConfigValidationError, "log_level"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_rejects_missing_required_fields(self) -> None:
        with self.assertRaisesRegex(ConfigValidationError, "mapping_path is required"):
            ClientConfigBuilder().build(
                RawYamlConfig({"device_path": "/dev/input/js0"}),
                CliOptions(command="dump_config"),
            )

    def test_client_config_builder_rejects_invalid_rates(self) -> None:
        raw_config = RawYamlConfig(
            {
                "device_path": "/dev/input/js0",
                "mapping_path": "default_mapping.yaml",
                "poll_rate_hz": 0,
                "server_host": "127.0.0.1",
                "server_port": 9000,
                "keep_alive_rate_hz": 1,
                "keep_alive_timeout_sec": 1,
            }
        )

        with self.assertRaisesRegex(ConfigValidationError, "poll_rate_hz"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="dump_config"))

    def test_client_config_builder_resolves_relative_mapping_path_from_config_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "configs" / "client.yaml"
            mapping_path = config_path.parent / "mapping.yaml"
            raw_config = _raw_client_config("mapping.yaml", config_path)

            config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.mapping_path, str(mapping_path.resolve()))

    def test_client_config_builder_keeps_absolute_mapping_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            mapping_path = Path(temp_dir) / "mapping.yaml"
            raw_config = _raw_client_config(str(mapping_path), Path(temp_dir) / "client.yaml")

            config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.mapping_path, str(mapping_path))

    def test_client_config_builder_parses_server_event_plugin_mapping(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["server_event_handler"] = {
            "module": "server_events_custom.py",
            "config": {"output_path": "/tmp/events.log"},
        }

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(
            config.server_event_handler,
            PluginConfig(
                module="server_events_custom.py",
                config={"output_path": "/tmp/events.log"},
            ),
        )

    def test_client_config_builder_rejects_missing_plugin_module(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["server_event_handler"] = {"config": {}}

        with self.assertRaisesRegex(ConfigValidationError, "server_event_handler.module"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_rejects_empty_plugin_module(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["server_event_handler"] = {"module": "", "config": {}}

        with self.assertRaisesRegex(ConfigValidationError, "server_event_handler.module"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_rejects_non_mapping_plugin_config(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["server_event_handler"] = {
            "module": "server_events_custom.py",
            "config": [],
        }

        with self.assertRaisesRegex(ConfigValidationError, "server_event_handler.config"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_defaults_notification_publisher(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.notification_publisher, (PluginConfig("console"),))

    def test_client_config_builder_parses_notification_publisher_string(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["notification_publisher"] = "console"

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(config.notification_publisher, (PluginConfig("console"),))

    def test_client_config_builder_parses_notification_publisher_mapping(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["notification_publisher"] = {
            "module": "notify_file.py",
            "config": {"output_path": "/tmp/alerts.log"},
        }

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(
            config.notification_publisher,
            (PluginConfig("notify_file.py", {"output_path": "/tmp/alerts.log"}),),
        )

    def test_client_config_builder_parses_notification_publisher_list(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["notification_publisher"] = [
            "console",
            {"module": "notify_file.py", "config": {"output_path": "/tmp/alerts.log"}},
        ]

        config = ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

        self.assertEqual(
            config.notification_publisher,
            (
                PluginConfig("console"),
                PluginConfig("notify_file.py", {"output_path": "/tmp/alerts.log"}),
            ),
        )

    def test_client_config_builder_rejects_empty_notification_publisher_list(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["notification_publisher"] = []

        with self.assertRaisesRegex(ConfigValidationError, "notification_publisher"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_rejects_invalid_notification_publisher_item(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["notification_publisher"] = ["console", []]

        with self.assertRaisesRegex(ConfigValidationError, r"notification_publisher\[1\]"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_rejects_notification_publisher_missing_module(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["notification_publisher"] = {"config": {}}

        with self.assertRaisesRegex(ConfigValidationError, "notification_publisher.module"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

    def test_client_config_builder_rejects_notification_publisher_non_mapping_config(self) -> None:
        raw_config = _raw_client_config("mapping.yaml", Path("client.yaml"))
        raw_config.values["notification_publisher"] = {"module": "console", "config": []}

        with self.assertRaisesRegex(ConfigValidationError, "notification_publisher.config"):
            ClientConfigBuilder().build(raw_config, CliOptions(command="run"))

@contextmanager
def _working_directory(path: Path):
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def _raw_client_config(mapping_path: str, source_path: Path) -> RawYamlConfig:
    return RawYamlConfig(
        {
            "device_path": "/dev/input/js0",
            "mapping_path": mapping_path,
            "poll_rate_hz": 50,
            "server_host": "127.0.0.1",
            "server_port": 9000,
            "keep_alive_rate_hz": 1,
            "keep_alive_timeout_sec": 1,
        },
        source_path,
    )


if __name__ == "__main__":
    unittest.main()
