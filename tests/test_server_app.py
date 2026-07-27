import unittest
from unittest.mock import patch

from bt_joy.protocol import (
    pack_frame,
    pack_keepalive_request,
    unpack_adapter_event,
    unpack_keepalive_response,
)
from bt_joy.server.config.models import AdapterEventStreamConfig, ServerConfig, StreamMonitorConfig
from bt_joy.server.runtime.ports import AdapterEvent
from bt_joy.server.runtime.app import ServerApplication


class _FakeClock:
    def __init__(self, monotonic_values=None, now_us_values=None) -> None:
        self.monotonic_values = list(monotonic_values or [0.0])
        self.now_us_values = list(now_us_values or [0])

    def monotonic(self) -> float:
        if len(self.monotonic_values) > 1:
            return self.monotonic_values.pop(0)
        return self.monotonic_values[0]

    def now_us(self) -> int:
        if len(self.now_us_values) > 1:
            return self.now_us_values.pop(0)
        return self.now_us_values[0]


class _FakeTransport:
    def __init__(self, received=None, interrupt: bool = False) -> None:
        self.received = list(received or [])
        self.interrupt = interrupt
        self.sent = []
        self.closed = False

    def receive(self):
        if self.interrupt:
            raise KeyboardInterrupt
        if self.received:
            return self.received.pop(0)
        return None

    def send(self, payload, address) -> None:
        self.sent.append((payload, address))

    def close(self) -> None:
        self.closed = True


class _FakeAdapter:
    def __init__(self, events=None) -> None:
        self.channel_writes = []
        self.failsafe_entries = []
        self.failsafe_exits = 0
        self.ticks = 0
        self.events = list(events or [])
        self.drain_count = 0

    def __enter__(self):
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "fake"

    def version(self) -> str:
        return "0.0"

    def startup_check(self) -> None:
        pass

    def write_channels(self, channels, sequence, timestamp_us) -> None:
        self.channel_writes.append((channels, sequence, timestamp_us))

    def enter_failsafe(self, reason: str) -> None:
        self.failsafe_entries.append(reason)

    def exit_failsafe(self) -> None:
        self.failsafe_exits += 1

    def tick(self) -> None:
        self.ticks += 1

    def drain_events(self):
        self.drain_count += 1
        return list(self.events)


class ServerApplicationTest(unittest.TestCase):
    def test_valid_joystick_packet_reaches_adapter_and_records_client(self) -> None:
        address = ("127.0.0.1", 9000)
        payload = pack_frame([1000, 1500, 2000], sequence=7, timestamp=123456)
        adapter = _FakeAdapter()
        app = ServerApplication(
            config=ServerConfig(),
            transport=_FakeTransport([(payload, address)]),
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.0, 10.0]),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()

        self.assertEqual(adapter.channel_writes, [([1000, 1500, 2000], 7, 123456)])
        self.assertEqual(app.state.latest_client_address, address)

    def test_keepalive_request_sends_response_and_records_client(self) -> None:
        address = ("127.0.0.1", 9000)
        payload = pack_keepalive_request(sequence=9, timestamp=1000)
        transport = _FakeTransport([(payload, address)])
        app = ServerApplication(
            config=ServerConfig(),
            transport=transport,
            adapter=_FakeAdapter(),
            clock=_FakeClock(monotonic_values=[10.0, 10.0], now_us_values=[2000]),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()

        self.assertEqual(len(transport.sent), 1)
        response, response_address = transport.sent[0]
        sequence, client_sent_at, server_received_at, delay_us = unpack_keepalive_response(response)
        self.assertEqual(response_address, address)
        self.assertEqual(sequence, 9)
        self.assertEqual(client_sent_at, 1000)
        self.assertEqual(server_received_at, 2000)
        self.assertEqual(delay_us, 1000)
        self.assertEqual(app.state.latest_client_address, address)

    def test_invalid_joystick_packet_is_dropped_without_crashing(self) -> None:
        adapter = _FakeAdapter()
        app = ServerApplication(
            config=ServerConfig(),
            transport=_FakeTransport([(b"bad", ("127.0.0.1", 9000))]),
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.0]),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()

        self.assertEqual(adapter.channel_writes, [])
        self.assertIsNone(app.state.latest_client_address)

    def test_invalid_keepalive_packet_is_dropped_without_crashing(self) -> None:
        adapter = _FakeAdapter()
        app = ServerApplication(
            config=ServerConfig(),
            transport=_FakeTransport([(b"BTKAbad", ("127.0.0.1", 9000))]),
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.0], now_us_values=[2000]),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()

        self.assertEqual(adapter.channel_writes, [])
        self.assertIsNone(app.state.latest_client_address)

    def test_joystick_timeout_enters_failsafe(self) -> None:
        adapter = _FakeAdapter()
        app = ServerApplication(
            config=ServerConfig(),
            transport=_FakeTransport(),
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.3]),
        )
        app.state.last_joystick_at = 10.0

        with patch("bt_joy.server.runtime.app.logger") as logger:
            app.process_once()

        self.assertEqual(adapter.failsafe_entries, ["joystick_timeout"])
        self.assertEqual(app.state.failsafe_reason, "joystick_timeout")
        logger.warning.assert_called_once_with("server entering failsafe: {}", "joystick_timeout")

    def test_full_stream_timeout_enters_failsafe(self) -> None:
        adapter = _FakeAdapter()
        app = ServerApplication(
            config=ServerConfig(),
            transport=_FakeTransport(),
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[11.1]),
        )
        app.state.last_joystick_at = 10.0
        app.state.last_keepalive_at = 10.0

        with patch("bt_joy.server.runtime.app.logger") as logger:
            app.process_once()

        self.assertEqual(adapter.failsafe_entries, ["stream_timeout"])
        self.assertEqual(app.state.failsafe_reason, "stream_timeout")
        logger.warning.assert_called_once_with("server entering failsafe: {}", "stream_timeout")

    def test_stream_recovery_exits_failsafe(self) -> None:
        adapter = _FakeAdapter()
        app = ServerApplication(
            config=ServerConfig(),
            transport=_FakeTransport(),
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.1]),
        )
        app.state.last_joystick_at = 10.0
        app.state.failsafe_reason = "joystick_timeout"

        with patch("bt_joy.server.runtime.app.logger") as logger:
            app.process_once()

        self.assertEqual(adapter.failsafe_exits, 1)
        self.assertIsNone(app.state.failsafe_reason)
        logger.info.assert_called_once_with("server exiting failsafe: {}", "joystick_timeout")

    def test_keyboard_interrupt_closes_transport(self) -> None:
        transport = _FakeTransport(interrupt=True)
        app = ServerApplication(
            config=ServerConfig(),
            transport=transport,
            adapter=_FakeAdapter(),
            clock=_FakeClock(),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.run()

        self.assertTrue(transport.closed)

    def test_adapter_event_stream_sends_after_interval_elapses(self) -> None:
        address = ("127.0.0.1", 9000)
        payload = pack_frame([1000], sequence=7, timestamp=123456)
        adapter = _FakeAdapter([AdapterEvent("mock_status", {"ticks": 1})])
        transport = _FakeTransport([(payload, address)])
        app = ServerApplication(
            config=ServerConfig(
                stream_monitor=StreamMonitorConfig(
                    joystick_timeout_s=999.0,
                    keep_alive_timeout_s=999.0,
                ),
                adapter_event_stream=AdapterEventStreamConfig(enabled=True, interval_s=1.0),
            ),
            transport=transport,
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.0, 10.0, 10.0, 10.5, 10.5, 11.0, 11.0], now_us_values=[5000]),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()
            app.process_once()
            app.process_once()

        self.assertEqual(adapter.drain_count, 1)
        self.assertEqual(len(transport.sent), 1)
        frame, sent_address = transport.sent[0]
        self.assertEqual(sent_address, address)
        sequence, timestamp, name, event_payload = unpack_adapter_event(frame)
        self.assertEqual(sequence, 0)
        self.assertEqual(timestamp, 5000)
        self.assertEqual(name, "mock_status")
        self.assertEqual(event_payload, {"ticks": 1})

    def test_adapter_event_stream_disabled_does_not_drain_events(self) -> None:
        adapter = _FakeAdapter([AdapterEvent("mock_status", {"ticks": 1})])
        app = ServerApplication(
            config=ServerConfig(
                adapter_event_stream=AdapterEventStreamConfig(enabled=False, interval_s=0.0),
            ),
            transport=_FakeTransport(),
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.0]),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()

        self.assertEqual(adapter.drain_count, 0)

    def test_adapter_events_are_drained_without_client_address(self) -> None:
        adapter = _FakeAdapter([AdapterEvent("mock_status", {"ticks": 1})])
        transport = _FakeTransport()
        app = ServerApplication(
            config=ServerConfig(
                adapter_event_stream=AdapterEventStreamConfig(enabled=True, interval_s=0.0),
            ),
            transport=transport,
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.0, 10.0]),
        )

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()

        self.assertEqual(adapter.drain_count, 1)
        self.assertEqual(transport.sent, [])

    def test_multiple_adapter_events_increment_sequence(self) -> None:
        address = ("127.0.0.1", 9000)
        adapter = _FakeAdapter(
            [
                AdapterEvent("first", {"value": 1}),
                AdapterEvent("second", {"value": 2}),
            ]
        )
        transport = _FakeTransport()
        app = ServerApplication(
            config=ServerConfig(
                adapter_event_stream=AdapterEventStreamConfig(enabled=True, interval_s=0.0),
            ),
            transport=transport,
            adapter=adapter,
            clock=_FakeClock(monotonic_values=[10.0, 10.0], now_us_values=[100, 200]),
        )
        app.state.latest_client_address = address

        with patch("bt_joy.server.runtime.app.logger"):
            app.process_once()

        self.assertEqual(len(transport.sent), 2)
        first_sequence, first_timestamp, first_name, first_payload = unpack_adapter_event(
            transport.sent[0][0]
        )
        second_sequence, second_timestamp, second_name, second_payload = unpack_adapter_event(
            transport.sent[1][0]
        )
        self.assertEqual((first_sequence, first_timestamp, first_name, first_payload), (0, 100, "first", {"value": 1}))
        self.assertEqual((second_sequence, second_timestamp, second_name, second_payload), (1, 200, "second", {"value": 2}))
        self.assertEqual(transport.sent[0][1], address)
        self.assertEqual(transport.sent[1][1], address)


if __name__ == "__main__":
    unittest.main()
