import contextlib
import importlib
import inspect
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from bt_joy import __version__
from bt_joy.client.commands import calibration as command_calibration
from bt_joy.client.commands import dump_config as command_dump_config
from bt_joy.client.commands import jtest as command_jtest
from bt_joy.client.commands import run as command_run
from bt_joy.client.commands import show as command_show
from bt_joy.client.commands import version as command_version
from bt_joy.client.cli import parse_cli_args
from bt_joy.client.common.errors import CommandError
from bt_joy.client.main import main
from bt_joy.client.config.models import (
    ChannelConfig,
    CliOptions,
    ClientConfig,
    CommandName,
    JoystickState,
    PluginConfig,
)


class ClientCliParserTest(unittest.TestCase):
    def test_version_returns_cli_options(self) -> None:
        options = parse_cli_args(["version"])

        self.assertEqual(options, CliOptions(command=CommandName.VERSION))

    def test_global_log_level_returns_cli_options(self) -> None:
        options = parse_cli_args(["--log-level", "DEBUG", "version"])

        self.assertEqual(options, CliOptions(command=CommandName.VERSION, log_level="DEBUG"))

    def test_dump_config_returns_config_path(self) -> None:
        options = parse_cli_args(["dump_config", "-c", "client.yaml"])

        self.assertEqual(options.command, CommandName.DUMP_CONFIG)
        self.assertEqual(options.config_path, Path("client.yaml"))

    def test_run_returns_overrides(self) -> None:
        options = parse_cli_args(
            [
                "--log-level",
                "debug",
                "run",
                "-c",
                "client.yaml",
                "-d",
                "/dev/input/js-test",
                "-f",
                "25",
                "-k",
                "2",
                "-t",
                "0.5",
            ]
        )

        self.assertEqual(options.command, CommandName.RUN)
        self.assertEqual(options.config_path, Path("client.yaml"))
        self.assertEqual(options.log_level, "DEBUG")
        self.assertEqual(options.device_path, "/dev/input/js-test")
        self.assertEqual(options.poll_rate_hz, 25.0)
        self.assertEqual(options.keep_alive_rate_hz, 2.0)
        self.assertEqual(options.keep_alive_timeout_sec, 0.5)

    def test_calibration_returns_device_and_output_overrides(self) -> None:
        options = parse_cli_args(
            ["calibration", "-d", "/dev/input/js1", "-o", "out/joy"]
        )

        self.assertEqual(options.command, CommandName.CALIBRATION)
        self.assertEqual(options.device_path, "/dev/input/js1")
        self.assertEqual(options.output_dir, Path("out/joy"))

    def test_show_returns_config_path(self) -> None:
        options = parse_cli_args(["show", "-c", "client.yaml"])

        self.assertEqual(options.command, CommandName.SHOW)
        self.assertEqual(options.config_path, Path("client.yaml"))

    def test_jtest_defaults_to_no_device_override(self) -> None:
        options = parse_cli_args(["jtest"])

        self.assertEqual(options.command, CommandName.JTEST)
        self.assertIsNone(options.device_path)

    def test_jtest_returns_device_override(self) -> None:
        options = parse_cli_args(["jtest", "-d", "/dev/input/js1"])

        self.assertEqual(options.command, CommandName.JTEST)
        self.assertEqual(options.device_path, "/dev/input/js1")


class ClientMainDispatchTest(unittest.TestCase):
    def test_main_dispatches_version(self) -> None:
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            main(["version"], standalone_mode=False)

        self.assertEqual(output.getvalue().strip(), __version__)

    def test_main_dispatches_dump_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "device_path: /dev/input/js-test",
                        "mapping_path: mapping.yaml",
                        "poll_rate_hz: 50",
                        "server_host: 192.168.1.50",
                        "server_port: 9000",
                        "keep_alive_rate_hz: 1",
                        "keep_alive_timeout_sec: 1",
                    ]
                ),
                encoding="utf-8",
            )
            output = io.StringIO()

            with contextlib.redirect_stdout(output):
                main(["dump_config", "-c", str(config_path)], standalone_mode=False)

        data = yaml.safe_load(output.getvalue())
        self.assertEqual(data["device_path"], "/dev/input/js-test")
        self.assertEqual(data["server_host"], "192.168.1.50")
        self.assertEqual(data["server_port"], 9000)
        self.assertEqual(data["server_event_handler"]["module"], "server_events_stdout")
        self.assertEqual(data["server_event_handler"]["config"], {})

    def test_main_dispatches_to_version_executor(self) -> None:
        with patch("bt_joy.client.commands.version.execute") as execute_version:
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                main(["version"], standalone_mode=False)

        execute_version.assert_called_once()
        self.assertEqual(output.getvalue().strip(), "")

    def test_main_does_not_load_config_for_version(self) -> None:
        with patch("bt_joy.client.main.YamlConfigLoader") as loader:
            with contextlib.redirect_stdout(io.StringIO()):
                main(["version"], standalone_mode=False)

        loader.assert_not_called()

    def test_main_does_not_load_config_for_jtest(self) -> None:
        with patch("bt_joy.client.main.YamlConfigLoader") as loader:
            with patch("bt_joy.client.commands.jtest.execute") as execute_jtest:
                main(["jtest"], standalone_mode=False)

        loader.assert_not_called()
        execute_jtest.assert_called_once()

    def test_main_configures_logging_for_version_from_cli(self) -> None:
        with patch("bt_joy.client.main._configure_logging") as configure_logging:
            with contextlib.redirect_stdout(io.StringIO()):
                main(["--log-level", "ERROR", "version"], standalone_mode=False)

        configure_logging.assert_called_once_with("ERROR")

    def test_main_loads_and_builds_config_before_config_backed_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "device_path: /dev/input/js-test",
                        "mapping_path: mapping.yaml",
                        "poll_rate_hz: 50",
                        "server_host: 192.168.1.50",
                        "server_port: 9000",
                        "keep_alive_rate_hz: 1",
                        "keep_alive_timeout_sec: 1",
                        "server_event_handler:",
                        "  module: server_events_custom.py",
                        "  config:",
                        "    enabled: true",
                    ]
                ),
                encoding="utf-8",
            )
            with patch("bt_joy.client.commands.dump_config.execute") as execute_dump_config:
                with patch("bt_joy.client.main._configure_logging") as configure_logging:
                    main(["dump_config", "-c", str(config_path)], standalone_mode=False)

        _options, config = execute_dump_config.call_args.args
        self.assertEqual(config.device_path, "/dev/input/js-test")
        self.assertEqual(config.server_host, "192.168.1.50")
        self.assertEqual(
            config.server_event_handler,
            PluginConfig(module="server_events_custom.py", config={"enabled": True}),
        )
        configure_logging.assert_called_once_with("INFO")

    def test_main_configures_logging_from_built_config_before_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "device_path: /dev/input/js-test",
                        "mapping_path: mapping.yaml",
                        "poll_rate_hz: 50",
                        "server_host: 192.168.1.50",
                        "server_port: 9000",
                        "keep_alive_rate_hz: 1",
                        "keep_alive_timeout_sec: 1",
                        "log_level: DEBUG",
                    ]
                ),
                encoding="utf-8",
            )
            with patch("bt_joy.client.commands.dump_config.execute"):
                with patch("bt_joy.client.main._configure_logging") as configure_logging:
                    main(["dump_config", "-c", str(config_path)], standalone_mode=False)

        configure_logging.assert_called_once_with("DEBUG")

    def test_main_dispatches_calibration_with_config_and_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "mapping_path: mapping.yaml",
                        "poll_rate_hz: 50",
                        "server_host: 192.168.1.50",
                        "server_port: 9000",
                        "keep_alive_rate_hz: 1",
                        "keep_alive_timeout_sec: 1",
                    ]
                ),
                encoding="utf-8",
            )
            with patch("bt_joy.client.commands.calibration.execute") as execute_calibration:
                main(
                    [
                        "calibration",
                        "-c",
                        str(config_path),
                        "-d",
                        "/dev/input/js-cal",
                        "-o",
                        str(Path(temp_dir) / "out"),
                    ],
                    standalone_mode=False,
                )

        options, config = execute_calibration.call_args.args
        self.assertEqual(options.output_dir, Path(temp_dir) / "out")
        self.assertEqual(config.device_path, "/dev/input/js-cal")

    def test_main_dispatches_run_with_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "device_path: /dev/input/js-test",
                        "mapping_path: mapping.yaml",
                        "poll_rate_hz: 50",
                        "server_host: 192.168.1.50",
                        "server_port: 9000",
                        "keep_alive_rate_hz: 1",
                        "keep_alive_timeout_sec: 1",
                    ]
                ),
                encoding="utf-8",
            )
            with patch("bt_joy.client.commands.run.execute") as execute_run:
                main(["run", "-c", str(config_path)], standalone_mode=False)

        _options, config = execute_run.call_args.args
        self.assertEqual(config.device_path, "/dev/input/js-test")
        self.assertEqual(config.server_host, "192.168.1.50")
        self.assertEqual(config.server_event_handler.module, "server_events_stdout")

    def test_main_rejects_invalid_server_event_handler_shape(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "client.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "device_path: /dev/input/js-test",
                        "mapping_path: mapping.yaml",
                        "poll_rate_hz: 50",
                        "server_host: 192.168.1.50",
                        "server_port: 9000",
                        "keep_alive_rate_hz: 1",
                        "keep_alive_timeout_sec: 1",
                        "server_event_handler: []",
                    ]
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(CommandError, "server_event_handler must be a string or mapping"):
                main(["dump_config", "-c", str(config_path)], standalone_mode=False)


class ClientCommandModuleTest(unittest.TestCase):
    def _config(self) -> ClientConfig:
        return ClientConfig(
            device_path="/dev/input/js0",
            mapping_path="mapping.yaml",
            poll_rate_hz=50.0,
            server_host="127.0.0.1",
            server_port=9000,
            keep_alive_rate_hz=1.0,
            keep_alive_timeout_sec=1.0,
        )

    def test_version_command_prints_version(self) -> None:
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            command_version.execute(CliOptions(command="version"))

        self.assertEqual(output.getvalue().strip(), __version__)

    def test_dump_config_command_prints_validated_yaml(self) -> None:
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            command_dump_config.execute(CliOptions(command="dump_config"), self._config())

        data = yaml.safe_load(output.getvalue())
        self.assertEqual(data["device_path"], "/dev/input/js0")
        self.assertEqual(data["mapping_path"], "mapping.yaml")

    def test_run_command_converts_mapping_errors(self) -> None:
        with patch("bt_joy.client.commands.run.MappingLoader") as loader:
            loader.return_value.load.side_effect = RuntimeError("bad mapping")

            with self.assertRaisesRegex(CommandError, "bad mapping"):
                command_run.execute(CliOptions(command="run"), self._config())

    def test_run_command_wires_runtime_dependencies(self) -> None:
        channels = (ChannelConfig(name="aux", source="constant", value=1500),)
        with patch("bt_joy.client.commands.run.MappingLoader") as loader:
            with patch("bt_joy.client.commands.run.ClientApplication") as app_class:
                with patch("bt_joy.client.commands.run.load_notification_publisher") as load_publisher:
                    with patch("bt_joy.client.commands.run.load_server_event_handler") as load_handler:
                        with patch("bt_joy.client.commands.run.log_startup_banner") as banner:
                            loader.return_value.load.return_value = channels

                            command_run.execute(CliOptions(command="run"), self._config())

        loader.return_value.load.assert_called_once_with("mapping.yaml")
        load_publisher.assert_called_once_with(self._config())
        load_handler.assert_called_once_with(self._config())
        kwargs = app_class.call_args.kwargs
        self.assertEqual(kwargs["channels"], channels)
        self.assertEqual(kwargs["config"].server_host, "127.0.0.1")
        self.assertEqual(kwargs["alerts"].publisher, load_publisher.return_value)
        self.assertEqual(kwargs["server_event_handler"], load_handler.return_value)
        app_class.return_value.run.assert_called_once()
        banner.assert_called_once_with(kwargs["config"], load_publisher.return_value)

    def test_run_banner_logs_version_and_server_address(self) -> None:
        class FakeNotificationPublisher:
            def name(self) -> str:
                return "console,notify2"

        with patch("bt_joy.client.commands.run.logger") as logger:
            command_run.log_startup_banner(self._config(), FakeNotificationPublisher())

        message, version, server_address, server_port, notification_publishers, server_event_handler = (
            logger.info.call_args.args
        )
        self.assertIn("client version: {}", message)
        self.assertIn("server address: {}", message)
        self.assertIn("server port: {}", message)
        self.assertIn("notification plugins: {}", message)
        self.assertIn("server event plugin: {}", message)
        self.assertEqual(version, __version__)
        self.assertEqual(server_address, "127.0.0.1")
        self.assertEqual(server_port, 9000)
        self.assertEqual(notification_publishers, "console,notify2")
        self.assertEqual(server_event_handler, "server_events_stdout")

    def test_show_command_prints_first_snapshot_and_changed_values(self) -> None:
        class FakeReader:
            def __init__(self) -> None:
                self.states = [
                    JoystickState(axes=[0], buttons=[0]),
                    JoystickState(axes=[0], buttons=[0]),
                    JoystickState(axes=[10], buttons=[1]),
                ]

            def poll(self) -> JoystickState:
                if not self.states:
                    raise KeyboardInterrupt
                return self.states.pop(0)

        channels = (
            ChannelConfig(name="roll", source="axis", index=0, in_min=0, in_max=10, out_min=1000, out_max=2000),
            ChannelConfig(name="arm", source="button", index=0, off=1000, on=2000),
        )
        output = io.StringIO()

        with patch("bt_joy.client.commands.show.time.sleep"):
            with contextlib.redirect_stdout(output):
                with self.assertRaises(KeyboardInterrupt):
                    command_show.run_show_loop(FakeReader(), channels, 50.0)

        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("\033[1m\033[36mjoystick\033[0m axes[0]=0 buttons[0]=0", lines[0])
        self.assertIn("\033[1m\033[35mmapping\033[0m roll=1000 arm=1000", lines[1])
        self.assertIn("\033[33maxes[0]=10\033[0m", lines[2])
        self.assertIn("\033[33mbuttons[0]=1\033[0m", lines[2])
        self.assertIn("\033[33mroll=2000\033[0m", lines[3])
        self.assertIn("\033[33marm=2000\033[0m", lines[3])

    def test_show_command_loads_relative_mapping_path_from_config_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            mapping_path = base / "mapping.yaml"
            mapping_path.write_text(
                "channels:\n  - name: aux\n    source: constant\n    value: 1500\n",
                encoding="utf-8",
            )
            config_path = base / "client.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "device_path: /dev/input/js-test",
                        "mapping_path: mapping.yaml",
                        "poll_rate_hz: 50",
                        "server_host: 127.0.0.1",
                        "server_port: 9000",
                        "keep_alive_rate_hz: 1",
                        "keep_alive_timeout_sec: 1",
                    ]
                ),
                encoding="utf-8",
            )

            with patch("bt_joy.client.commands.show.JoystickReader") as reader_class:
                reader_class.return_value.__enter__.side_effect = KeyboardInterrupt
                with contextlib.redirect_stdout(io.StringIO()):
                    main(["show", "-c", str(config_path)], standalone_mode=False)

        args, _kwargs = reader_class.call_args
        self.assertEqual(args[0], "/dev/input/js-test")

    def test_show_command_converts_mapping_errors(self) -> None:
        with patch("bt_joy.client.commands.show.MappingLoader") as loader:
            loader.return_value.load.side_effect = RuntimeError("bad mapping")

            with self.assertRaisesRegex(CommandError, "bad mapping"):
                command_show.execute(CliOptions(command="show"), self._config())

    def test_show_command_loads_configured_mapping_path(self) -> None:
        config = self._config()
        config = ClientConfig(
            device_path=config.device_path,
            mapping_path=str(Path("/tmp/resolved_mapping.yaml")),
            poll_rate_hz=config.poll_rate_hz,
            server_host=config.server_host,
            server_port=config.server_port,
            keep_alive_rate_hz=config.keep_alive_rate_hz,
            keep_alive_timeout_sec=config.keep_alive_timeout_sec,
            high_latency_threshold_ms=config.high_latency_threshold_ms,
            notification_publisher=config.notification_publisher,
            server_event_handler=config.server_event_handler,
            log_level=config.log_level,
            joystick_name=config.joystick_name,
            config_path=config.config_path,
        )

        with patch("bt_joy.client.commands.show.MappingLoader") as loader:
            with patch("bt_joy.client.commands.show.JoystickReader") as reader_class:
                reader_class.return_value.__enter__.side_effect = KeyboardInterrupt

                command_show.execute(CliOptions(command="show"), config)

        loader.return_value.load.assert_called_once_with("/tmp/resolved_mapping.yaml")

    def test_jtest_command_prints_first_snapshot_and_changed_values(self) -> None:
        class FakeReader:
            def __init__(self) -> None:
                self.states = [
                    JoystickState(axes=[0], buttons=[0]),
                    JoystickState(axes=[0], buttons=[0]),
                    JoystickState(axes=[10], buttons=[1]),
                ]

            def poll(self) -> JoystickState:
                if not self.states:
                    raise KeyboardInterrupt
                return self.states.pop(0)

        output = io.StringIO()

        with patch("bt_joy.client.commands.jtest.time.sleep"):
            with contextlib.redirect_stdout(output):
                with self.assertRaises(KeyboardInterrupt):
                    command_jtest.run_jtest_loop(FakeReader(), 50.0)

        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("\033[1m\033[36maxes\033[0m [0]=0", lines[0])
        self.assertIn("\033[1m\033[35mbuttons\033[0m [0]=0", lines[1])
        self.assertIn("\033[33m[0]=10\033[0m", lines[2])
        self.assertIn("\033[33m[0]=1\033[0m", lines[3])

    def test_jtest_command_uses_default_device_path(self) -> None:
        with patch("bt_joy.client.commands.jtest.JoystickReader") as reader_class:
            reader_class.return_value.__enter__.side_effect = KeyboardInterrupt

            command_jtest.execute(CliOptions(command="jtest"))

        reader_class.assert_called_once_with("/dev/input/js0")

    def test_jtest_command_uses_cli_device_path(self) -> None:
        with patch("bt_joy.client.commands.jtest.JoystickReader") as reader_class:
            reader_class.return_value.__enter__.side_effect = KeyboardInterrupt

            command_jtest.execute(CliOptions(command="jtest", device_path="/dev/input/js1"))

        reader_class.assert_called_once_with("/dev/input/js1")

    def test_jtest_command_converts_joystick_errors(self) -> None:
        with patch("bt_joy.client.commands.jtest.JoystickReader") as reader_class:
            reader_class.return_value.__enter__.side_effect = RuntimeError("bad joystick")

            with self.assertRaisesRegex(CommandError, "bad joystick"):
                command_jtest.execute(CliOptions(command="jtest"))

    def test_calibration_command_prints_written_paths(self) -> None:
        output = io.StringIO()

        with patch(
            "bt_joy.client.commands.calibration.run_calibration",
            return_value=(Path("client.yaml"), Path("mapping.yaml")),
        ) as run_calibration:
            with contextlib.redirect_stdout(output):
                command_calibration.execute(
                    CliOptions(command="calibration", output_dir=Path("out")),
                    self._config(),
                )

        run_calibration.assert_called_once()
        self.assertIn("Wrote client.yaml", output.getvalue())
        self.assertIn("Wrote mapping.yaml", output.getvalue())

    def test_calibration_command_defaults_output_dir_to_output_subfolder(self) -> None:
        with patch(
            "bt_joy.client.commands.calibration.run_calibration",
            return_value=(Path("output/client.yaml"), Path("output/mapping.yaml")),
        ) as run_calibration:
            with contextlib.redirect_stdout(io.StringIO()):
                command_calibration.execute(CliOptions(command="calibration"), self._config())

        self.assertEqual(run_calibration.call_args.kwargs["output_dir"], Path("output"))

    def test_calibration_command_converts_errors(self) -> None:
        with patch(
            "bt_joy.client.commands.calibration.run_calibration",
            side_effect=RuntimeError("adapter failed"),
        ):
            with self.assertRaisesRegex(CommandError, "adapter failed"):
                command_calibration.execute(CliOptions(command="calibration"), self._config())


class ClientModuleStructureTest(unittest.TestCase):
    def test_client_modules_have_functionality_docstrings_and_import_cleanly(self) -> None:
        module_names = [
            "bt_joy.client",
            "bt_joy.client.input.calibration",
            "bt_joy.client.cli",
            "bt_joy.client.commands.calibration",
            "bt_joy.client.commands.dump_config",
            "bt_joy.client.commands.jtest",
            "bt_joy.client.commands.run",
            "bt_joy.client.commands.show",
            "bt_joy.client.commands.version",
            "bt_joy.client.runtime.alerts",
            "bt_joy.client.runtime.app",
            "bt_joy.client.config.builder",
            "bt_joy.client.config.loader",
            "bt_joy.client.common.errors",
            "bt_joy.client.input.joystick",
            "bt_joy.client.runtime.keep_alive",
            "bt_joy.client.mapping.mapper",
            "bt_joy.client.mapping.loader",
            "bt_joy.client.main",
            "bt_joy.client.config.models",
            "bt_joy.client.notifications.loader",
            "bt_joy.client.runtime.ports",
            "bt_joy.client.server_events.loader",
            "bt_joy.client.plugins",
            "bt_joy.client.plugins.server_events_stdout",
            "bt_joy.udp.transport",
        ]

        for module_name in module_names:
            with self.subTest(module_name=module_name):
                module = importlib.import_module(module_name)
                self.assertTrue(inspect.getdoc(module))

    def test_click_is_used_only_in_cli_module(self) -> None:
        client_dir = Path(__file__).parents[1] / "bt_joy" / "client"
        offenders = []
        for path in client_dir.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            if path.name != "cli.py" and ("import click" in text or "click." in text):
                offenders.append(path.name)

        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
