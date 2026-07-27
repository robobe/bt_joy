import os
import tempfile
import textwrap
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch

from bt_joy.client.runtime.alerts import JoystickAlert
from bt_joy.client.config.models import ClientConfig, PluginConfig
from bt_joy.client.notifications.loader import (
    NotificationPublisherLoadError,
    load_notification_publisher,
)


class NotificationPublisherLoaderTest(unittest.TestCase):
    def _config(
        self,
        publishers: tuple[PluginConfig, ...],
    ) -> ClientConfig:
        return ClientConfig(
            device_path="/dev/input/js0",
            mapping_path="mapping.yaml",
            poll_rate_hz=50.0,
            server_host="127.0.0.1",
            server_port=9000,
            keep_alive_rate_hz=1.0,
            keep_alive_timeout_sec=1.0,
            notification_publisher=publishers,
        )

    def test_console_alias_loads_default_publisher(self) -> None:
        publisher = load_notification_publisher(self._config((PluginConfig("console"),)))

        self.assertEqual(publisher.name(), "console")
        self.assertEqual(publisher.version(), "0.1.0")

    def test_notify2_file_plugin_loads_default_publisher(self) -> None:
        fake_notify2 = FakeNotify2()

        with patch.dict("sys.modules", {"notify2": fake_notify2}):
            publisher = load_notification_publisher(
                self._config((PluginConfig(str(_notify2_plugin_path())),))
            )

        self.assertEqual(publisher.name(), "notify2")
        self.assertEqual(publisher.version(), "0.1.0")

    def test_notify2_publisher_initializes_and_publishes_default_notification(self) -> None:
        fake_notify2 = FakeNotify2()
        publisher = _load_notify2_publisher(fake_notify2, {})

        with publisher:
            publisher.publish(
                JoystickAlert("joystick.no_server", "error", "timeout", True, 1.0, {})
            )

        self.assertEqual(fake_notify2.init_calls, ["bt-joy"])
        self.assertEqual(
            fake_notify2.notifications[0].args,
            ("joystick.no_server", "timeout", "dialog-error"),
        )
        self.assertEqual(fake_notify2.notifications[0].urgency, fake_notify2.URGENCY_CRITICAL)
        self.assertEqual(fake_notify2.notifications[0].timeout, 5000)
        self.assertTrue(fake_notify2.notifications[0].shown)

    def test_notify2_publisher_applies_config_overrides(self) -> None:
        fake_notify2 = FakeNotify2()
        publisher = _load_notify2_publisher(
            fake_notify2,
            {
                "app_name": "My Python Service",
                "timeout_ms": 2500,
                "title": "Service Alert",
                "icon_by_severity": {"warning": "custom-warning"},
            },
        )

        with publisher:
            publisher.publish(
                JoystickAlert("joystick.high_latency", "warning", "slow", True, 1.0, {})
            )

        self.assertEqual(fake_notify2.init_calls, ["My Python Service"])
        self.assertEqual(
            fake_notify2.notifications[0].args,
            ("Service Alert", "slow", "custom-warning"),
        )
        self.assertEqual(fake_notify2.notifications[0].urgency, fake_notify2.URGENCY_NORMAL)
        self.assertEqual(fake_notify2.notifications[0].timeout, 2500)

    def test_notify2_publisher_uses_low_urgency_for_clear_events(self) -> None:
        fake_notify2 = FakeNotify2()
        publisher = _load_notify2_publisher(fake_notify2, {})

        publisher.publish(
            JoystickAlert("joystick.no_server", "info", "recovered", False, 1.0, {})
        )

        self.assertEqual(fake_notify2.notifications[0].args[2], "dialog-information")
        self.assertEqual(fake_notify2.notifications[0].urgency, fake_notify2.URGENCY_LOW)

    def test_loads_plugin_from_file_and_calls_setup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "notify_custom.py"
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

                        def publish(self, event):
                            pass

                    def register():
                        return CustomPlugin
                    """
                ),
                encoding="utf-8",
            )

            publisher = load_notification_publisher(
                self._config((PluginConfig(str(plugin_path), {"name": "custom_notify"}),))
            )

        self.assertEqual(publisher.name(), "custom_notify")

    def test_relative_file_plugin_resolves_from_config_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir) / "configs"
            plugin_dir = Path(temp_dir) / "plugins"
            config_dir.mkdir()
            plugin_dir.mkdir()
            _write_plugin(plugin_dir / "notify_custom.py", "config_relative")
            config = self._config((PluginConfig("../plugins/notify_custom.py"),))
            config = ClientConfig(
                device_path=config.device_path,
                mapping_path=config.mapping_path,
                poll_rate_hz=config.poll_rate_hz,
                server_host=config.server_host,
                server_port=config.server_port,
                keep_alive_rate_hz=config.keep_alive_rate_hz,
                keep_alive_timeout_sec=config.keep_alive_timeout_sec,
                notification_publisher=config.notification_publisher,
                server_event_handler=config.server_event_handler,
                config_path=config_dir / "client.yaml",
            )

            publisher = load_notification_publisher(config)

        self.assertEqual(publisher.name(), "config_relative")

    def test_relative_file_plugin_uses_current_working_directory_without_config_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = _write_plugin(Path(temp_dir) / "notify_custom.py", "cwd_relative")
            with _working_directory(Path(temp_dir)):
                publisher = load_notification_publisher(
                    self._config((PluginConfig(plugin_path.name),))
                )

        self.assertEqual(publisher.name(), "cwd_relative")

    def test_loads_multiple_plugins_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            first_path = _write_plugin(Path(temp_dir) / "first.py", "first")
            second_path = _write_plugin(Path(temp_dir) / "second.py", "second")

            publisher = load_notification_publisher(
                self._config(
                    (
                        PluginConfig(str(first_path)),
                        PluginConfig(str(second_path)),
                    )
                )
            )

        self.assertEqual(publisher.name(), "first,second")

    def test_composite_publishes_to_all_plugins_after_failure(self) -> None:
        events: list[str] = []

        class FailingPlugin:
            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                pass

            def name(self):
                return "failing"

            def version(self):
                return "0.0"

            def setup(self, config):
                pass

            def publish(self, event):
                events.append("failing")
                raise RuntimeError("boom")

        class WorkingPlugin(FailingPlugin):
            def name(self):
                return "working"

            def publish(self, event):
                events.append("working")

        from bt_joy.client.runtime.alerts import CompositeNotificationPublisher

        publisher = CompositeNotificationPublisher((FailingPlugin(), WorkingPlugin()))
        publisher.publish(
            JoystickAlert("joystick.no_server", "error", "timeout", True, 1.0, {})
        )

        self.assertEqual(events, ["failing", "working"])

    def test_load_rejects_missing_register(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "missing_register.py"
            plugin_path.write_text("VALUE = 1\n", encoding="utf-8")

            with self.assertRaisesRegex(NotificationPublisherLoadError, "register"):
                load_notification_publisher(self._config((PluginConfig(str(plugin_path)),)))

    def test_load_rejects_register_with_required_parameters(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "bad_register_signature.py"
            plugin_path.write_text(
                "def register(config):\n    return object\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(NotificationPublisherLoadError, "must not require parameters"):
                load_notification_publisher(self._config((PluginConfig(str(plugin_path)),)))

    def test_load_rejects_non_class_register_return(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin_path = Path(temp_dir) / "bad_register_return.py"
            plugin_path.write_text(
                "def register():\n    return object()\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(NotificationPublisherLoadError, "must return a plugin class"):
                load_notification_publisher(self._config((PluginConfig(str(plugin_path)),)))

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

            with self.assertRaisesRegex(NotificationPublisherLoadError, "NotificationPublisher"):
                load_notification_publisher(self._config((PluginConfig(str(plugin_path)),)))

    def test_load_rejects_non_python_file_path(self) -> None:
        with self.assertRaisesRegex(NotificationPublisherLoadError, "must be a .py file path"):
            load_notification_publisher(self._config((PluginConfig("/tmp/plugin.txt"),)))


def _write_plugin(path: Path, name: str) -> Path:
    path.write_text(
        textwrap.dedent(
            f"""
            class CustomPlugin:
                def setup(self, config):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *_exc):
                    pass

                def name(self):
                    return "{name}"

                def version(self):
                    return "0.0"

                def publish(self, event):
                    pass

            def register():
                return CustomPlugin
            """
        ),
        encoding="utf-8",
    )
    return path


def _notify2_plugin_path() -> Path:
    return Path(__file__).resolve().parents[1] / "bt_joy/client/plugins/notification_notify2.py"


def _load_notify2_publisher(fake_notify2: "FakeNotify2", config: dict[str, object]):
    with patch.dict("sys.modules", {"notify2": fake_notify2}):
        publisher = load_notification_publisher(
            ClientConfig(
                device_path="/dev/input/js0",
                mapping_path="mapping.yaml",
                poll_rate_hz=50.0,
                server_host="127.0.0.1",
                server_port=9000,
                keep_alive_rate_hz=1.0,
                keep_alive_timeout_sec=1.0,
                notification_publisher=(PluginConfig(str(_notify2_plugin_path()), config),),
            )
        )
    return publisher


@contextmanager
def _working_directory(path: Path):
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


class FakeNotify2(SimpleNamespace):
    URGENCY_LOW = 1
    URGENCY_NORMAL = 2
    URGENCY_CRITICAL = 3

    def __init__(self) -> None:
        super().__init__()
        self.init_calls: list[str] = []
        self.notifications: list[FakeNotification] = []

    def init(self, app_name: str) -> None:
        self.init_calls.append(app_name)

    def Notification(self, title: str, message: str, icon: str) -> "FakeNotification":
        notification = FakeNotification(title, message, icon)
        self.notifications.append(notification)
        return notification


class FakeNotification:
    def __init__(self, title: str, message: str, icon: str) -> None:
        self.args = (title, message, icon)
        self.urgency: int | None = None
        self.timeout: int | None = None
        self.shown = False

    def set_urgency(self, urgency: int) -> None:
        self.urgency = urgency

    def set_timeout(self, timeout: int) -> None:
        self.timeout = timeout

    def show(self) -> None:
        self.shown = True


if __name__ == "__main__":
    unittest.main()
