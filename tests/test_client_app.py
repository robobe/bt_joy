import contextlib
import io
import unittest
from typing import Any
from unittest.mock import patch

from bt_joy.client.runtime.alerts import InMemoryNotificationPublisher, JoystickAlertMonitor
from bt_joy.client.runtime.app import ClientApplication
from bt_joy.client.runtime.keep_alive import KeepAliveEvent
from bt_joy.client.runtime.keep_alive import KeepAliveService
from bt_joy.client.config.models import ChannelConfig, ClientConfig, JoystickState
from bt_joy.udp.transport import UdpPacket
from bt_joy.protocol import (
    is_keepalive_request,
    pack_adapter_event,
    pack_keepalive_response,
    unpack_frame,
    unpack_keepalive_request,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1.0
        self.us = 1_000_000

    def monotonic(self) -> float:
        return self.now

    def timestamp_us(self) -> int:
        self.us += 1000
        return self.us

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeJoystick:
    def __init__(self, state: JoystickState | None = None) -> None:
        self.state = state or JoystickState(axes=[0], buttons=[1])

    def poll(self) -> JoystickState:
        return self.state


class FakeTransport:
    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.incoming: list[bytes] = []
        self.fail_next_send = False

    def __enter__(self) -> "FakeTransport":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def send(self, packet: bytes) -> None:
        if self.fail_next_send:
            self.fail_next_send = False
            raise OSError("send failed")
        self.sent.append(packet)

    def receive_available(self) -> list[UdpPacket]:
        packets = [UdpPacket(payload=item, address=("127.0.0.1", 9000)) for item in self.incoming]
        self.incoming = []
        return packets


class FakeServerEventHandler:
    def __init__(self) -> None:
        self.events: list[tuple[int, int, str, dict[str, Any]]] = []

    def __enter__(self) -> "FakeServerEventHandler":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "fake"

    def version(self) -> str:
        return "0.0"

    def handle_event(
        self,
        sequence: int,
        timestamp_us: int,
        name: str,
        payload: dict[str, Any],
    ) -> None:
        self.events.append((sequence, timestamp_us, name, payload))


class FakeBackend:
    def __init__(self, events: list[list[object]]) -> None:
        self.events = events
        self.sent_channels: list[list[int]] = []

    def __enter__(self) -> "FakeBackend":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def send_channels(self, channels: list[int], sequence: int, timestamp_us: int) -> None:
        _ = (sequence, timestamp_us)
        self.sent_channels.append(channels)

    def tick(self, now: float, timestamp_us: int) -> list[object]:
        _ = (now, timestamp_us)
        if self.events:
            return self.events.pop(0)
        return []


class ClientApplicationTest(unittest.TestCase):
    def _app(
        self,
    ) -> tuple[
        ClientApplication,
        FakeTransport,
        FakeClock,
        InMemoryNotificationPublisher,
        FakeServerEventHandler,
    ]:
        config = ClientConfig(
            device_path="/dev/input/js0",
            mapping_path="mapping.yaml",
            poll_rate_hz=50.0,
            server_host="127.0.0.1",
            server_port=9000,
            keep_alive_rate_hz=1.0,
            keep_alive_timeout_sec=0.5,
            high_latency_threshold_ms=10.0,
        )
        channels = (
            ChannelConfig(
                name="roll",
                source="axis",
                index=0,
                in_min=0,
                in_max=10,
                out_min=1000,
                out_max=2000,
            ),
            ChannelConfig(name="arm", source="button", index=0, off=1000, on=2000),
        )
        transport = FakeTransport()
        clock = FakeClock()
        publisher = InMemoryNotificationPublisher()
        server_event_handler = FakeServerEventHandler()
        app = ClientApplication(
            config=config,
            channels=channels,
            joystick_factory=lambda: FakeJoystick(),
            transport=transport,
            keepalive=KeepAliveService(1.0, 0.5, 10.0),
            alerts=JoystickAlertMonitor(publisher),
            server_event_handler=server_event_handler,
            clock=clock,
        )
        return app, transport, clock, publisher, server_event_handler

    def test_run_once_sends_mapped_frame_and_keepalive(self) -> None:
        app, transport, _clock, _publisher, _handler = self._app()

        app.run_once(FakeJoystick(JoystickState(axes=[10], buttons=[1])), now=1.0)

        frame_sequence, _sent_at, channels = unpack_frame(transport.sent[0])
        self.assertEqual(frame_sequence, 0)
        self.assertEqual(channels, [2000, 2000])
        self.assertTrue(is_keepalive_request(transport.sent[1]))
        self.assertEqual(app.frame_sequence, 1)

    def test_frame_sequence_does_not_increment_on_failed_frame_send(self) -> None:
        app, transport, _clock, _publisher, _handler = self._app()
        transport.fail_next_send = True

        app.run_once(FakeJoystick(), now=1.0)

        self.assertEqual(app.frame_sequence, 0)
        self.assertEqual(len(transport.sent), 1)
        self.assertTrue(is_keepalive_request(transport.sent[0]))

    def test_keepalive_response_clears_no_server_and_reports_high_latency(self) -> None:
        app, transport, clock, publisher, _handler = self._app()
        app.run_once(FakeJoystick(), now=1.0)
        request_sequence, request_timestamp = unpack_keepalive_request(transport.sent[1])
        transport.incoming.append(
            pack_keepalive_response(request_sequence, request_timestamp, request_timestamp + 100)
        )

        app.run_once(FakeJoystick(), now=1.020)

        self.assertTrue(
            any(event.subject == "joystick.high_latency" and event.active for event in publisher.events)
        )

    def test_keepalive_timeout_publishes_no_server(self) -> None:
        app, _transport, _clock, publisher, _handler = self._app()
        app.run_once(FakeJoystick(), now=1.0)

        app.run_once(FakeJoystick(), now=1.6)

        self.assertTrue(
            any(event.subject == "joystick.no_server" and event.active for event in publisher.events)
        )

    def test_mavlink_backend_timeout_event_publishes_no_server(self) -> None:
        config = ClientConfig(
            device_path="/dev/input/js0",
            mapping_path="mapping.yaml",
            poll_rate_hz=50.0,
            server_host="127.0.0.1",
            server_port=9000,
            keep_alive_rate_hz=1.0,
            keep_alive_timeout_sec=0.5,
        )
        publisher = InMemoryNotificationPublisher()
        app = ClientApplication(
            config=config,
            channels=(ChannelConfig(name="roll", source="constant", value=1500),),
            joystick_factory=lambda: FakeJoystick(),
            backend=FakeBackend(
                [[KeepAliveEvent(kind="timeout", message="mavlink server heartbeat timed out")]]
            ),
            alerts=JoystickAlertMonitor(publisher),
            server_event_handler=FakeServerEventHandler(),
            clock=FakeClock(),
        )

        app.run_once(FakeJoystick(), now=1.0)

        self.assertEqual(len(publisher.events), 1)
        self.assertEqual(publisher.events[0].subject, "joystick.no_server")
        self.assertTrue(publisher.events[0].active)
        self.assertEqual(publisher.events[0].message, "mavlink server heartbeat timed out")

    def test_mavlink_backend_healthy_event_clears_no_server(self) -> None:
        config = ClientConfig(
            device_path="/dev/input/js0",
            mapping_path="mapping.yaml",
            poll_rate_hz=50.0,
            server_host="127.0.0.1",
            server_port=9000,
            keep_alive_rate_hz=1.0,
            keep_alive_timeout_sec=0.5,
        )
        publisher = InMemoryNotificationPublisher()
        app = ClientApplication(
            config=config,
            channels=(ChannelConfig(name="roll", source="constant", value=1500),),
            joystick_factory=lambda: FakeJoystick(),
            backend=FakeBackend(
                [[KeepAliveEvent(kind="timeout")], [KeepAliveEvent(kind="healthy")]]
            ),
            alerts=JoystickAlertMonitor(publisher),
            server_event_handler=FakeServerEventHandler(),
            clock=FakeClock(),
        )

        app.run_once(FakeJoystick(), now=1.0)
        app.run_once(FakeJoystick(), now=1.1)

        self.assertEqual(
            [(event.subject, event.active) for event in publisher.events],
            [("joystick.no_server", True), ("joystick.no_server", False)],
        )

    def test_server_adapter_event_reaches_handler(self) -> None:
        app, transport, _clock, _publisher, handler = self._app()
        transport.incoming.append(
            pack_adapter_event(
                "mock_status",
                {"severity": "info", "ticks": 1},
                sequence=1,
                timestamp=123,
            )
        )

        app.run_once(FakeJoystick(), now=1.0)

        self.assertEqual(handler.events, [(1, 123, "mock_status", {"severity": "info", "ticks": 1})])

    def test_malformed_server_adapter_event_logs_warning_and_continues(self) -> None:
        app, transport, _clock, _publisher, handler = self._app()
        bad_packet = bytearray(pack_adapter_event("mock_status", {"severity": "info"}, 1, 123))
        bad_packet[-1] ^= 0xFF
        transport.incoming.append(bytes(bad_packet))

        with patch("bt_joy.client.backends.udp.logger") as logger:
            app.run_once(FakeJoystick(), now=1.0)

        logger.log.assert_any_call(
            "WARNING",
            "invalid server event packet: {}",
            unittest.mock.ANY,
        )
        self.assertEqual(handler.events, [])

    def test_unknown_inbound_packet_is_ignored(self) -> None:
        app, transport, _clock, publisher, handler = self._app()
        transport.incoming.append(b"unknown")
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            app.run_once(FakeJoystick(), now=1.0)

        self.assertEqual(output.getvalue(), "")
        self.assertEqual(publisher.events, [])
        self.assertEqual(handler.events, [])


if __name__ == "__main__":
    unittest.main()
