import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

from bt_joy.server.adapters.loader import AdapterLoadError, CompositeServerAdapter, load_adapters
from bt_joy.server.adapters.mock import MockOutputAdapter
from bt_joy.server.adapters.zmq import ZmqOutputAdapter
from bt_joy.server.config.models import AdapterConfig, ServerConfig


VALID_FILE_ADAPTER = """
class FileOutputAdapter:
    def __init__(self, config=None):
        self.config = dict(config or {})

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        pass

    def name(self):
        return "file"

    def version(self):
        return "0.1.0"

    def startup_check(self):
        pass

    def write_channels(self, channels, sequence, timestamp_us):
        pass

    def enter_failsafe(self, reason):
        pass

    def exit_failsafe(self):
        pass

    def tick(self):
        pass

    def drain_events(self):
        return []


def create_adapter(config=None):
    return FileOutputAdapter(config)
"""


class AdapterLoaderTest(unittest.TestCase):
    def test_mock_adapter_implements_required_contract(self) -> None:
        adapter = MockOutputAdapter({"label": "test"})

        self.assertEqual(adapter.name(), "mock")
        self.assertEqual(adapter.version(), "0.1.0")
        adapter.startup_check()
        adapter.write_channels([1000, 1500], 1, 123)
        adapter.enter_failsafe("joystick_timeout")
        adapter.exit_failsafe()
        adapter.tick()

        self.assertEqual(adapter.channel_writes, [([1000, 1500], 1, 123)])
        self.assertEqual(adapter.failsafe_entries, ["joystick_timeout"])
        self.assertEqual(adapter.failsafe_exits, 1)
        self.assertEqual(adapter.ticks, 1)
        events = adapter.drain_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].name, "mock_status")
        self.assertEqual(
            events[0].payload,
            {
                "channel_writes": 1,
                "failsafe_entries": 1,
                "failsafe_exits": 1,
                "severity": "info",
                "ticks": 1,
            },
        )

    def test_load_adapters_loads_default_mock_adapter(self) -> None:
        adapters = load_adapters(
            ServerConfig(
                adapters={
                    "mock": AdapterConfig(module="bt_joy.server.adapters.mock"),
                }
            )
        )

        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].name(), "mock")
        self.assertEqual(adapters[0].version(), "0.1.0")

    def test_load_adapters_supports_mock_alias(self) -> None:
        adapters = load_adapters(
            ServerConfig(
                adapters={
                    "mock": AdapterConfig(module="mock"),
                }
            )
        )

        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].name(), "mock")
        self.assertEqual(adapters[0].version(), "0.1.0")

    def test_load_adapters_supports_zmq_alias(self) -> None:
        adapters = load_adapters(
            ServerConfig(
                adapters={
                    "zmq": AdapterConfig(module="zmq"),
                }
            )
        )

        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].name(), "zmq")
        self.assertEqual(adapters[0].version(), "0.1.0")

    def test_zmq_adapter_opens_pub_sub_sockets_from_config(self) -> None:
        fake_zmq = FakeZmq()
        adapter = ZmqOutputAdapter(
            {
                "publish": {
                    "protocol": "tcp",
                    "endpoint": "127.0.0.1:5555",
                    "bind": False,
                },
                "subscribe": {
                    "protocol": "ipc",
                    "endpoint": "/tmp/external.ipc",
                    "bind": True,
                    "topics": ["external.one", "external.two"],
                },
            }
        )

        with _fake_zmq_dependencies(fake_zmq):
            with adapter:
                adapter.startup_check()

        pub_socket, sub_socket = fake_zmq.context.sockets
        self.assertEqual(pub_socket.connects, ["tcp://127.0.0.1:5555"])
        self.assertEqual(sub_socket.binds, ["ipc:///tmp/external.ipc"])
        self.assertEqual(sub_socket.subscriptions, ["external.one", "external.two"])
        self.assertTrue(pub_socket.closed)
        self.assertTrue(sub_socket.closed)
        self.assertTrue(fake_zmq.context.terminated)

    def test_zmq_adapter_publishes_joystick_state_messagepack(self) -> None:
        fake_zmq = FakeZmq()
        adapter = ZmqOutputAdapter({})

        with _fake_zmq_dependencies(fake_zmq):
            with adapter:
                adapter.write_channels([1000, 1500], 7, 123)

        topic, payload = fake_zmq.context.sockets[0].sent[0]
        self.assertEqual(topic, b"joystick.state")
        self.assertEqual(
            payload,
            {
                "type": "joystick_state",
                "sequence": 7,
                "timestamp_us": 123,
                "channels": [1000, 1500],
            },
        )

    def test_zmq_adapter_publishes_failsafe_messages(self) -> None:
        fake_zmq = FakeZmq()
        adapter = ZmqOutputAdapter({})

        with _fake_zmq_dependencies(fake_zmq):
            with adapter:
                adapter.enter_failsafe("joystick_timeout")
                adapter.exit_failsafe()

        sent = fake_zmq.context.sockets[0].sent
        self.assertEqual(sent[0][0], b"joystick.failsafe")
        self.assertEqual(
            sent[0][1],
            {
                "type": "failsafe",
                "active": True,
                "reason": "joystick_timeout",
            },
        )
        self.assertEqual(sent[1][0], b"joystick.failsafe")
        self.assertEqual(
            sent[1][1],
            {
                "type": "failsafe",
                "active": False,
                "reason": None,
            },
        )

    def test_zmq_adapter_tick_queues_inbound_events_up_to_limit(self) -> None:
        fake_zmq = FakeZmq()
        adapter = ZmqOutputAdapter(
            {
                "subscribe": {
                    "max_messages_per_tick": 2,
                },
            }
        )

        with _fake_zmq_dependencies(fake_zmq):
            with adapter:
                sub_socket = fake_zmq.context.sockets[1]
                sub_socket.incoming.extend(
                    [
                        [b"external.one", {"command": "first"}],
                        [b"external.two", {"command": "second"}],
                        [b"external.three", {"command": "third"}],
                    ]
                )
                adapter.tick()
                events = adapter.drain_events()

        self.assertEqual(len(events), 2)
        self.assertEqual(events[0].name, "zmq_external")
        self.assertEqual(
            events[0].payload,
            {"topic": "external.one", "payload": {"command": "first"}},
        )
        self.assertEqual(
            events[1].payload,
            {"topic": "external.two", "payload": {"command": "second"}},
        )

    def test_zmq_adapter_drops_malformed_inbound_messages(self) -> None:
        fake_zmq = FakeZmq()
        adapter = ZmqOutputAdapter({})

        with _fake_zmq_dependencies(fake_zmq):
            with adapter:
                sub_socket = fake_zmq.context.sockets[1]
                sub_socket.incoming.extend(
                    [
                        [b"missing_payload"],
                        [b"bad_payload", FakeMsgpack.BAD_PAYLOAD],
                        [b"external.good", {"ok": True}],
                    ]
                )
                adapter.tick()
                events = adapter.drain_events()

        self.assertEqual(len(events), 1)
        self.assertEqual(
            events[0].payload,
            {"topic": "external.good", "payload": {"ok": True}},
        )

    def test_zmq_adapter_queue_limit_drops_oldest_event(self) -> None:
        fake_zmq = FakeZmq()
        adapter = ZmqOutputAdapter(
            {
                "subscribe": {
                    "max_messages_per_tick": 3,
                    "max_queue_size": 2,
                },
            }
        )

        with _fake_zmq_dependencies(fake_zmq):
            with adapter:
                sub_socket = fake_zmq.context.sockets[1]
                sub_socket.incoming.extend(
                    [
                        [b"external.one", {"index": 1}],
                        [b"external.two", {"index": 2}],
                        [b"external.three", {"index": 3}],
                    ]
                )
                adapter.tick()
                events = adapter.drain_events()

        self.assertEqual(
            [event.payload["payload"] for event in events],
            [{"index": 2}, {"index": 3}],
        )

    def test_load_adapters_loads_external_importable_module(self) -> None:
        module_name = "my_user_adapters.mock_adapter"
        package = types.ModuleType("my_user_adapters")
        module = types.ModuleType(module_name)
        module.create_adapter = lambda _config: MockOutputAdapter({"external": True})
        sys.modules["my_user_adapters"] = package
        sys.modules[module_name] = module
        try:
            config = ServerConfig(
                adapters={"external": AdapterConfig(module=module_name)}
            )

            adapters = load_adapters(config)
        finally:
            sys.modules.pop(module_name, None)
            sys.modules.pop("my_user_adapters", None)

        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].name(), "mock")
        self.assertEqual(adapters[0].config, {"external": True})

    def test_load_adapters_loads_absolute_file_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter_path = Path(temp_dir) / "file_adapter.py"
            adapter_path.write_text(VALID_FILE_ADAPTER, encoding="utf-8")

            adapters = load_adapters(
                ServerConfig(
                    adapters={
                        "file": AdapterConfig(
                            module=str(adapter_path),
                            config={"label": "absolute"},
                        ),
                    }
                )
            )

        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].name(), "file")
        self.assertEqual(adapters[0].config, {"label": "absolute"})

    def test_load_adapters_loads_relative_file_path_from_cwd(self) -> None:
        original_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter_path = Path(temp_dir) / "relative_adapter.py"
            adapter_path.write_text(VALID_FILE_ADAPTER, encoding="utf-8")
            try:
                os.chdir(temp_dir)

                adapters = load_adapters(
                    ServerConfig(
                        adapters={
                            "file": AdapterConfig(
                                module="relative_adapter.py",
                                config={"label": "relative"},
                            ),
                        }
                    )
                )
            finally:
                os.chdir(original_cwd)

        self.assertEqual(len(adapters), 1)
        self.assertEqual(adapters[0].name(), "file")
        self.assertEqual(adapters[0].config, {"label": "relative"})

    def test_load_adapters_fails_for_missing_file_path(self) -> None:
        config = ServerConfig(
            adapters={"bad": AdapterConfig(module="/tmp/bt_joy_missing_adapter.py")}
        )

        with self.assertRaisesRegex(AdapterLoadError, "file not found"):
            load_adapters(config)

    def test_load_adapters_fails_for_file_path_without_factory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter_path = Path(temp_dir) / "missing_factory.py"
            adapter_path.write_text("VALUE = 1\n", encoding="utf-8")
            config = ServerConfig(
                adapters={"bad": AdapterConfig(module=str(adapter_path))}
            )

            with self.assertRaisesRegex(AdapterLoadError, "must define create_adapter"):
                load_adapters(config)

    def test_load_adapters_fails_for_file_path_missing_required_method(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter_path = Path(temp_dir) / "bad_contract.py"
            adapter_path.write_text(
                "class BadAdapter:\n"
                "    pass\n"
                "\n"
                "def create_adapter(config=None):\n"
                "    return BadAdapter()\n",
                encoding="utf-8",
            )
            config = ServerConfig(
                adapters={"bad": AdapterConfig(module=str(adapter_path))}
            )

            with self.assertRaisesRegex(AdapterLoadError, "missing required methods"):
                load_adapters(config)

    def test_load_adapters_fails_for_missing_module(self) -> None:
        config = ServerConfig(
            adapters={"bad": AdapterConfig(module="bt_joy.server.adapters.missing")}
        )

        with self.assertRaisesRegex(AdapterLoadError, "failed to load adapter bad"):
            load_adapters(config)

    def test_load_adapters_fails_for_missing_required_method(self) -> None:
        module_name = "bt_joy.server.adapters.bad_contract_test"
        module = types.ModuleType(module_name)

        class _BadAdapter:
            pass

        module.create_adapter = lambda _config: _BadAdapter()
        sys.modules[module_name] = module
        try:
            config = ServerConfig(
                adapters={"bad": AdapterConfig(module=module_name)}
            )

            with self.assertRaisesRegex(AdapterLoadError, "missing required methods"):
                load_adapters(config)
        finally:
            sys.modules.pop(module_name, None)

    def test_composite_adapter_forwards_callbacks(self) -> None:
        first = MockOutputAdapter()
        second = MockOutputAdapter()
        composite = CompositeServerAdapter([first, second])

        composite.startup_check()
        composite.write_channels([1000], 2, 456)
        composite.enter_failsafe("stream_timeout")
        composite.exit_failsafe()
        composite.tick()

        self.assertEqual(first.channel_writes, [([1000], 2, 456)])
        self.assertEqual(second.channel_writes, [([1000], 2, 456)])
        self.assertEqual(first.failsafe_entries, ["stream_timeout"])
        self.assertEqual(second.failsafe_entries, ["stream_timeout"])
        self.assertEqual(first.failsafe_exits, 1)
        self.assertEqual(second.failsafe_exits, 1)
        self.assertEqual(first.ticks, 1)
        self.assertEqual(second.ticks, 1)


class _FakeDependencyPatch:
    def __init__(self, fake_zmq: "FakeZmq") -> None:
        self.fake_zmq = fake_zmq
        self.previous_zmq: object | None = None
        self.previous_msgpack: object | None = None

    def __enter__(self) -> None:
        self.previous_zmq = sys.modules.get("zmq")
        self.previous_msgpack = sys.modules.get("msgpack")
        sys.modules["zmq"] = self.fake_zmq
        sys.modules["msgpack"] = FakeMsgpack()

    def __exit__(self, *_exc: object) -> None:
        if self.previous_zmq is None:
            sys.modules.pop("zmq", None)
        else:
            sys.modules["zmq"] = self.previous_zmq
        if self.previous_msgpack is None:
            sys.modules.pop("msgpack", None)
        else:
            sys.modules["msgpack"] = self.previous_msgpack


def _fake_zmq_dependencies(fake_zmq: "FakeZmq") -> _FakeDependencyPatch:
    return _FakeDependencyPatch(fake_zmq)


class FakeMsgpack:
    BAD_PAYLOAD = object()

    def packb(self, payload: object, use_bin_type: bool = False) -> object:
        return payload

    def unpackb(self, payload: object, raw: bool = False) -> object:
        if payload is self.BAD_PAYLOAD:
            raise ValueError("bad msgpack")
        return payload


class FakeZmq:
    PUB = "PUB"
    SUB = "SUB"
    SUBSCRIBE = "SUBSCRIBE"
    NOBLOCK = 1

    class Again(Exception):
        pass

    def __init__(self) -> None:
        self.context = FakeZmqContext(self)

    def Context(self) -> "FakeZmqContext":
        return self.context


class FakeZmqContext:
    def __init__(self, zmq_module: FakeZmq) -> None:
        self.zmq_module = zmq_module
        self.sockets: list[FakeZmqSocket] = []
        self.terminated = False

    def socket(self, socket_type: str) -> "FakeZmqSocket":
        socket = FakeZmqSocket(self.zmq_module, socket_type)
        self.sockets.append(socket)
        return socket

    def term(self) -> None:
        self.terminated = True


class FakeZmqSocket:
    def __init__(self, zmq_module: FakeZmq, socket_type: str) -> None:
        self.zmq_module = zmq_module
        self.socket_type = socket_type
        self.binds: list[str] = []
        self.connects: list[str] = []
        self.subscriptions: list[str] = []
        self.sent: list[list[object]] = []
        self.incoming: list[list[object]] = []
        self.closed = False

    def bind(self, endpoint: str) -> None:
        self.binds.append(endpoint)

    def connect(self, endpoint: str) -> None:
        self.connects.append(endpoint)

    def setsockopt_string(self, option: str, value: str) -> None:
        self.subscriptions.append(value)

    def send_multipart(self, message: list[object]) -> None:
        self.sent.append(message)

    def recv_multipart(self, flags: int = 0) -> list[object]:
        if not self.incoming:
            raise self.zmq_module.Again()
        return self.incoming.pop(0)

    def close(self) -> None:
        self.closed = True


if __name__ == "__main__":
    unittest.main()
