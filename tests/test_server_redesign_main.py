import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from click.testing import CliRunner

from bt_joy import __version__
from bt_joy.server.commands import run as command_run
from bt_joy.server.commands import run_mavlink as command_run_mavlink
from bt_joy.server.cli import _cli
from bt_joy.server.cli import parse_cli_args
from bt_joy.server.config.builder import ConfigValidationError, ServerConfigBuilder
from bt_joy.server.common.errors import CommandError
from bt_joy.server.main import main
from bt_joy.server.config.models import (
    AdapterConfig,
    CliOptions,
    CommandName,
    MavlinkListenerConfig,
    RawYamlConfig,
    ServerConfig,
)
from bt_joy.server.mavlink.models import (
    CommunicationResumedEvent,
    CommunicationTimeoutStage,
    NoCommunicationEvent,
    RcChannelsOverrideEvent,
)


class ServerCliParserTest(unittest.TestCase):
    def test_help_includes_run_and_dump_config_examples(self) -> None:
        result = CliRunner().invoke(_cli, ["--help"])

        self.assertEqual(result.exit_code, 0)
        self.assertIn("bt-joy-server run -c server.yaml -p 5010", result.output)
        self.assertIn("bt-joy-server run_mavlink -c server.yaml", result.output)
        self.assertIn(
            "bt-joy-server dump_config -c server.yaml > effective-server.yaml",
            result.output,
        )

    def test_version_returns_cli_options(self) -> None:
        options = parse_cli_args(["version"])

        self.assertEqual(options, CliOptions(command=CommandName.VERSION))

    def test_dump_config_without_path_returns_cli_options(self) -> None:
        options = parse_cli_args(["dump_config"])

        self.assertEqual(options, CliOptions(command=CommandName.DUMP_CONFIG))

    def test_dump_config_returns_config_path(self) -> None:
        options = parse_cli_args(["dump_config", "-c", "server.yaml"])

        self.assertEqual(options.command, CommandName.DUMP_CONFIG)
        self.assertEqual(options.config_path, Path("server.yaml"))

    def test_run_returns_config_and_overrides(self) -> None:
        options = parse_cli_args(
            [
                "--log-level",
                "debug",
                "run",
                "-c",
                "server.yaml",
                "-a",
                "127.0.0.1",
                "-p",
                "5006",
                "-t",
                "0.5",
            ]
        )

        self.assertEqual(options.command, CommandName.RUN)
        self.assertEqual(options.config_path, Path("server.yaml"))
        self.assertEqual(options.log_level, "DEBUG")
        self.assertEqual(options.bind_host, "127.0.0.1")
        self.assertEqual(options.bind_port, 5006)
        self.assertEqual(options.joystick_timeout_s, 0.5)

    def test_run_mavlink_returns_config_path_without_overrides(self) -> None:
        options = parse_cli_args(["run_mavlink", "-c", "server.yaml"])

        self.assertEqual(options.command, CommandName.RUN_MAVLINK)
        self.assertEqual(options.config_path, Path("server.yaml"))
        self.assertIsNone(options.bind_host)
        self.assertIsNone(options.bind_port)
        self.assertIsNone(options.joystick_timeout_s)


class ServerMainDispatchTest(unittest.TestCase):
    def test_main_dispatches_version(self) -> None:
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            main(["version"], standalone_mode=False)

        self.assertEqual(output.getvalue().strip(), __version__)

    def test_main_does_not_load_config_for_version(self) -> None:
        with patch("bt_joy.server.main.YamlConfigLoader") as loader:
            with contextlib.redirect_stdout(io.StringIO()):
                main(["version"], standalone_mode=False)

        loader.assert_not_called()

    def test_main_dispatches_default_dump_config(self) -> None:
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            main(["dump_config"], standalone_mode=False)

        data = yaml.safe_load(output.getvalue())
        self.assertEqual(data["server"]["bind_host"], "0.0.0.0")
        self.assertEqual(data["server"]["bind_port"], 9000)
        self.assertEqual(data["stream_monitor"]["joystick_timeout_s"], 0.25)
        self.assertEqual(data["adapter_event_stream"]["enabled"], True)
        self.assertEqual(data["adapter_event_stream"]["interval_s"], 1.0)
        self.assertIn("mock", data["adapters"])
        self.assertEqual(data["mavlink_listener"]["connection"], "udpin:0.0.0.0:14550")
        self.assertEqual(data["mavlink_listener"]["channel_count"], 18)

    def test_main_dispatches_dump_config_from_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "server.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "server:",
                        "  bind_host: 127.0.0.1",
                        "  bind_port: 5007",
                        "stream_monitor:",
                        "  joystick_timeout_s: 0.75",
                        "adapter_event_stream:",
                        "  enabled: false",
                        "  interval_s: 2.5",
                        "adapters:",
                        "  mock:",
                        "    module: tests.mock_adapter",
                        "    config:",
                        "      failsafe_channels: [1500, 1500, 1000, 1500, 1000, 1000, 1000, 1000]",
                    ]
                ),
                encoding="utf-8",
            )
            output = io.StringIO()

            with contextlib.redirect_stdout(output):
                main(["dump_config", "-c", str(config_path)], standalone_mode=False)

        data = yaml.safe_load(output.getvalue())
        self.assertEqual(data["server"]["bind_host"], "127.0.0.1")
        self.assertEqual(data["server"]["bind_port"], 5007)
        self.assertEqual(data["server"]["receive_timeout_s"], 0.02)
        self.assertEqual(data["stream_monitor"]["joystick_timeout_s"], 0.75)
        self.assertEqual(data["stream_monitor"]["keep_alive_timeout_s"], 1.0)
        self.assertEqual(data["adapter_event_stream"]["enabled"], False)
        self.assertEqual(data["adapter_event_stream"]["interval_s"], 2.5)
        self.assertEqual(data["adapters"]["mock"]["module"], "tests.mock_adapter")

    def test_server_config_builder_parses_mavlink_listener_yaml(self) -> None:
        raw_config = RawYamlConfig(
            {
                "mavlink_listener": {
                    "connection": "udpin:127.0.0.1:14551",
                    "source_system": 42,
                    "source_component": 3,
                    "heartbeat_rate_hz": 2.0,
                    "communication_timeout_stage1_s": 4.0,
                    "communication_timeout_stage2_s": 8.0,
                    "receive_timeout_s": 0.2,
                    "channel_count": 8,
                }
            }
        )

        config = ServerConfigBuilder().build(raw_config, CliOptions(command=CommandName.RUN_MAVLINK))

        self.assertEqual(
            config.mavlink_listener,
            MavlinkListenerConfig(
                connection="udpin:127.0.0.1:14551",
                source_system=42,
                source_component=3,
                heartbeat_rate_hz=2.0,
                communication_timeout_stage1_s=4.0,
                communication_timeout_stage2_s=8.0,
                receive_timeout_s=0.2,
                channel_count=8,
            ),
        )

    def test_server_config_builder_maps_legacy_mavlink_timeout_to_stage1(self) -> None:
        raw_config = RawYamlConfig({"mavlink_listener": {"communication_timeout_s": 4.0}})

        config = ServerConfigBuilder().build(raw_config, CliOptions(command=CommandName.RUN_MAVLINK))

        self.assertEqual(config.mavlink_listener.communication_timeout_stage1_s, 4.0)
        self.assertEqual(config.mavlink_listener.communication_timeout_stage2_s, 5.0)

    def test_server_config_builder_rejects_invalid_mavlink_timeout_order(self) -> None:
        raw_config = RawYamlConfig(
            {
                "mavlink_listener": {
                    "communication_timeout_stage1_s": 5.0,
                    "communication_timeout_stage2_s": 5.0,
                }
            }
        )

        with self.assertRaisesRegex(ConfigValidationError, "communication_timeout_stage2_s"):
            ServerConfigBuilder().build(raw_config, CliOptions(command=CommandName.RUN_MAVLINK))

    def test_server_config_builder_rejects_invalid_mavlink_listener_values(self) -> None:
        raw_config = RawYamlConfig(
            {
                "mavlink_listener": {
                    "connection": "udpin:127.0.0.1:14551",
                    "channel_count": 19,
                }
            }
        )

        with self.assertRaisesRegex(ConfigValidationError, "mavlink_listener.channel_count"):
            ServerConfigBuilder().build(raw_config, CliOptions(command=CommandName.RUN_MAVLINK))

    def test_main_dump_config_applies_defaults_for_partial_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "server.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "server:",
                        "  bind_port: 5010",
                    ]
                ),
                encoding="utf-8",
            )
            output = io.StringIO()

            with contextlib.redirect_stdout(output):
                main(["dump_config", "-c", str(config_path)], standalone_mode=False)

        data = yaml.safe_load(output.getvalue())
        self.assertEqual(data["server"]["bind_host"], "0.0.0.0")
        self.assertEqual(data["server"]["bind_port"], 5010)
        self.assertEqual(data["stream_monitor"]["keep_alive_timeout_s"], 1.0)
        self.assertEqual(data["adapter_event_stream"]["enabled"], True)
        self.assertEqual(data["adapter_event_stream"]["interval_s"], 1.0)
        self.assertEqual(
            data["adapters"]["mock"]["module"],
            "bt_joy.server.adapters.mock",
        )

    def test_server_config_builder_rejects_negative_adapter_event_interval(self) -> None:
        raw_config = RawYamlConfig(
            {
                "adapter_event_stream": {
                    "enabled": True,
                    "interval_s": -1.0,
                }
            }
        )

        with self.assertRaisesRegex(ConfigValidationError, "interval_s"):
            ServerConfigBuilder().build(raw_config, CliOptions(command=CommandName.DUMP_CONFIG))

    def test_main_dump_config_missing_file_fails_clearly(self) -> None:
        with self.assertRaisesRegex(CommandError, "failed to read server config"):
            main(["dump_config", "-c", "missing-server.yaml"], standalone_mode=False)

    def test_main_dump_config_invalid_yaml_shape_fails_clearly(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "server.yaml"
            config_path.write_text("- not\n- a\n- mapping\n", encoding="utf-8")

            with self.assertRaisesRegex(CommandError, "server config must be a YAML mapping"):
                main(["dump_config", "-c", str(config_path)], standalone_mode=False)

    def test_main_run_uses_default_config(self) -> None:
        with patch("bt_joy.server.commands.run.UdpPacketTransport") as transport, patch(
            "bt_joy.server.commands.run.ServerApplication",
        ) as app_class, patch("bt_joy.server.commands.run.log_startup_banner") as banner:
            main(["run"], standalone_mode=False)

        transport.assert_called_once_with("0.0.0.0", 9000, 0.02)
        app_class.return_value.run.assert_called_once_with()
        banner.assert_called_once()
        self.assertEqual(app_class.call_args.kwargs["adapter"].adapters[0].name(), "mock")

    def test_main_dispatches_run_mavlink_with_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "server.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "mavlink_listener:",
                        "  connection: udpin:127.0.0.1:14551",
                    ]
                ),
                encoding="utf-8",
            )
            with patch("bt_joy.server.commands.run_mavlink.execute") as execute:
                main(["run_mavlink", "-c", str(config_path)], standalone_mode=False)

        _options, config = execute.call_args.args
        self.assertEqual(config.mavlink_listener.connection, "udpin:127.0.0.1:14551")

    def test_main_run_uses_config_and_cli_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "server.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "server:",
                        "  bind_host: 0.0.0.0",
                        "  bind_port: 5007",
                        "  receive_timeout_s: 0.1",
                        "stream_monitor:",
                        "  joystick_timeout_s: 0.75",
                    ]
                ),
                encoding="utf-8",
            )

            with patch("bt_joy.server.commands.run.UdpPacketTransport") as transport, patch(
                "bt_joy.server.commands.run.ServerApplication",
            ) as app_class, patch("bt_joy.server.commands.run.log_startup_banner") as banner:
                main(
                    [
                        "run",
                        "-c",
                        str(config_path),
                        "-a",
                        "127.0.0.1",
                        "-p",
                        "5011",
                        "-t",
                        "0.2",
                    ],
                    standalone_mode=False,
                )

        transport.assert_called_once_with("127.0.0.1", 5011, 0.1)
        config = app_class.call_args.kwargs["config"]
        self.assertEqual(config.stream_monitor.joystick_timeout_s, 0.2)
        app_class.return_value.run.assert_called_once_with()
        banner.assert_called_once()

    def test_run_banner_logs_version_and_loaded_adapters(self) -> None:
        config = ServerConfig(
            adapters={
                "mock": AdapterConfig(module="bt_joy.server.adapters.mock"),
            }
        )
        adapters = [
            type(
                "_Adapter",
                (),
                {"name": lambda self: "mock", "version": lambda self: "0.1.0"},
            )()
        ]

        with patch("bt_joy.server.commands.run.logger") as logger:
            command_run.log_startup_banner(config, adapters)

        message, version, listen_address, listen_port, adapters = logger.info.call_args.args
        self.assertIn("server version: {}", message)
        self.assertIn("listen address: {}", message)
        self.assertIn("listen port: {}", message)
        self.assertEqual(version, __version__)
        self.assertEqual(listen_address, "0.0.0.0")
        self.assertEqual(listen_port, 9000)
        self.assertIn("        - mock 0.1.0", adapters)

    def test_main_run_fails_before_udp_when_adapter_load_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "server.yaml"
            config_path.write_text(
                "\n".join(
                    [
                        "adapters:",
                        "  bad:",
                        "    module: bt_joy.server.adapters.missing",
                    ]
                ),
                encoding="utf-8",
            )

            with patch("bt_joy.server.commands.run.UdpPacketTransport") as transport:
                with self.assertRaisesRegex(CommandError, "failed to load adapter bad"):
                    main(["run", "-c", str(config_path)], standalone_mode=False)

        transport.assert_not_called()

    def test_run_mavlink_command_print_callbacks(self) -> None:
        rc_event = RcChannelsOverrideEvent(
            channels=(1000, 1500),
            target_system=1,
            target_component=2,
            source_system=255,
            source_component=0,
            received_at=10.0,
        )
        timeout_event = NoCommunicationEvent(
            last_seen_at=10.0,
            timeout_s=1.0,
            detected_at=11.0,
            stage=CommunicationTimeoutStage.STAGE1,
        )
        resume_event = CommunicationResumedEvent(
            last_seen_at=10.0,
            resumed_at=12.0,
            previous_stage=CommunicationTimeoutStage.STAGE1,
        )
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            command_run_mavlink.print_rc_channels_override(rc_event)
            command_run_mavlink.print_no_communication(timeout_event)
            command_run_mavlink.print_communication_resumed(resume_event)

        self.assertEqual(
            output.getvalue().splitlines(),
            [
                "rc channels=(1000, 1500) target=1:2 source=255:0",
                "mavlink communication timeout stage=stage1 last_seen_at=10.0 timeout_s=1.0 detected_at=11.0",
                "mavlink communication resumed previous_stage=stage1 last_seen_at=10.0 resumed_at=12.0",
            ],
        )

    def test_run_mavlink_command_uses_listener_and_converts_errors(self) -> None:
        config = ServerConfig(
            mavlink_listener=MavlinkListenerConfig(connection="udpin:127.0.0.1:14551")
        )

        with patch("bt_joy.server.commands.run_mavlink.MavlinkServerListener") as listener:
            listener.return_value.run_forever.side_effect = RuntimeError("bad mavlink")

            with self.assertRaisesRegex(CommandError, "bad mavlink"):
                command_run_mavlink.execute(CliOptions(command=CommandName.RUN_MAVLINK), config)

        listener.assert_called_once()
        listener_config = listener.call_args.kwargs["config"]
        self.assertEqual(listener_config.connection, "udpin:127.0.0.1:14551")

    def test_main_run_fails_before_udp_when_adapter_startup_check_fails(self) -> None:
        class _BadStartupAdapter:
            def __enter__(self):
                return self

            def __exit__(self, *_exc: object) -> None:
                pass

            def startup_check(self) -> None:
                raise RuntimeError("not ready")

        with patch(
            "bt_joy.server.commands.run.load_adapters",
            return_value=[_BadStartupAdapter()],
        ), patch("bt_joy.server.commands.run.UdpPacketTransport") as transport:
            with self.assertRaisesRegex(
                CommandError,
                "adapter startup_check failed: not ready",
            ):
                main(["run"], standalone_mode=False)

        transport.assert_not_called()


if __name__ == "__main__":
    unittest.main()
