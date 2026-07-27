from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


class ZmqMockExampleTest(unittest.TestCase):
    def test_parse_args_uses_adapter_defaults(self) -> None:
        module = _load_zmq_mock()

        args = module.parse_args([])

        self.assertEqual(args.server_pub_endpoint, "ipc:///tmp/bt_joy_server_pub.ipc")
        self.assertEqual(args.external_pub_endpoint, "ipc:///tmp/bt_joy_external_pub.ipc")
        self.assertIsNone(args.subscribe_topics)
        self.assertEqual(args.publish_topic, "bt_joy.external")
        self.assertEqual(args.publish_rate_hz, 1.0)

    def test_make_external_event_payload(self) -> None:
        module = _load_zmq_mock()

        payload = module.make_external_event(3, 123456)

        self.assertEqual(
            payload,
            {
                "type": "mock_external_event",
                "sequence": 3,
                "timestamp_us": 123456,
                "message": "hello from zmq mock",
            },
        )

    def test_payload_round_trip_with_fake_msgpack(self) -> None:
        module = _load_zmq_mock()
        fake_msgpack = FakeMsgpack()
        payload = module.make_external_event(1, 100)

        encoded = module.encode_payload(fake_msgpack, payload)
        decoded = module.decode_payload(fake_msgpack, encoded)

        self.assertEqual(decoded, payload)


class FakeMsgpack:
    def packb(self, payload: object, use_bin_type: bool = False) -> object:
        return payload

    def unpackb(self, payload: object, raw: bool = False) -> object:
        return payload


def _load_zmq_mock():
    path = Path(__file__).resolve().parents[1] / "examples/zmq_mock.py"
    spec = spec_from_file_location("_bt_joy_zmq_mock_example", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"failed to load {path}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    unittest.main()
