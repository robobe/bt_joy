import unittest
from unittest.mock import patch

from bt_joy.client.backends.mavlink import MavlinkClientBackend
from bt_joy.client.runtime.keep_alive import KeepAliveEvent
from bt_joy.mavlink.models import MavlinkClientConfig


class _FakeMav:
    def __init__(self) -> None:
        self.rc_calls = []
        self.heartbeat_calls = []
        self.mavlink = type(
            "FakeConstants",
            (),
            {
                "MAV_TYPE_GCS": 6,
                "MAV_AUTOPILOT_INVALID": 8,
                "MAV_STATE_ACTIVE": 4,
            },
        )

    def rc_channels_override_send(
        self,
        target_system,
        target_component,
        chan1_raw,
        chan2_raw,
        chan3_raw,
        chan4_raw,
        chan5_raw,
        chan6_raw,
        chan7_raw,
        chan8_raw,
        chan9_raw,
        chan10_raw,
        chan11_raw,
        chan12_raw,
        chan13_raw,
        chan14_raw,
        chan15_raw,
        chan16_raw,
        chan17_raw,
        chan18_raw,
    ) -> None:
        self.rc_calls.append(
            (
                target_system,
                target_component,
                chan1_raw,
                chan2_raw,
                chan3_raw,
                chan4_raw,
                chan5_raw,
                chan6_raw,
                chan7_raw,
                chan8_raw,
                chan9_raw,
                chan10_raw,
                chan11_raw,
                chan12_raw,
                chan13_raw,
                chan14_raw,
                chan15_raw,
                chan16_raw,
                chan17_raw,
                chan18_raw,
            )
        )

    def heartbeat_send(self, *args) -> None:
        self.heartbeat_calls.append(args)


class _FakeConnection:
    def __init__(self) -> None:
        self.mav = _FakeMav()
        self.closed = False
        self.messages = []
        self.recv_calls = []

    def close(self) -> None:
        self.closed = True

    def recv_match(self, **kwargs):
        self.recv_calls.append(kwargs)
        if self.messages:
            return self.messages.pop(0)
        return None


class _FakeMessage:
    def __init__(self, source_system: int = 1, source_component: int = 0) -> None:
        self._source_system = source_system
        self._source_component = source_component

    def get_srcSystem(self) -> int:
        return self._source_system

    def get_srcComponent(self) -> int:
        return self._source_component


class _FakeMav8(_FakeMav):
    def rc_channels_override_send(
        self,
        target_system,
        target_component,
        chan1_raw,
        chan2_raw,
        chan3_raw,
        chan4_raw,
        chan5_raw,
        chan6_raw,
        chan7_raw,
        chan8_raw,
    ) -> None:
        self.rc_calls.append(
            (
                target_system,
                target_component,
                chan1_raw,
                chan2_raw,
                chan3_raw,
                chan4_raw,
                chan5_raw,
                chan6_raw,
                chan7_raw,
                chan8_raw,
            )
        )


class _FakeConnection8(_FakeConnection):
    def __init__(self) -> None:
        self.mav = _FakeMav8()
        self.closed = False


class MavlinkClientBackendTest(unittest.TestCase):
    def test_sends_rc_channels_override_with_eighteen_padded_channels(self) -> None:
        connection = _FakeConnection()
        config = MavlinkClientConfig(
            connection="udpout:127.0.0.1:14550",
            target_system=2,
            target_component=3,
        )
        backend = MavlinkClientBackend(config, connection_factory=lambda _config: connection)

        with backend:
            backend.send_channels([1000, 1500, 2000], sequence=7, timestamp_us=123)

        call = connection.mav.rc_calls[0]
        self.assertEqual(call[:2], (2, 3))
        self.assertEqual(call[2:5], (1000, 1500, 2000))
        self.assertEqual(call[5:], (0,) * 15)
        self.assertEqual(len(call[2:]), 18)
        self.assertTrue(connection.closed)

    def test_warns_once_when_mapped_channels_exceed_sender_support(self) -> None:
        connection = _FakeConnection8()
        config = MavlinkClientConfig(connection="udpout:127.0.0.1:14550")
        backend = MavlinkClientBackend(config, connection_factory=lambda _config: connection)

        with backend, patch("bt_joy.client.backends.mavlink.logger") as logger:
            backend.send_channels([1500] * 9, sequence=1, timestamp_us=100)
            backend.send_channels([1500] * 9, sequence=2, timestamp_us=200)

        logger.log.assert_called_once_with(
            "WARNING",
            "pymavlink RC_CHANNELS_OVERRIDE sender supports {} channels; "
            "dropping channels above {}. Use a MAVLink 2 dialect for all 18 channels.",
            8,
            8,
        )

    def test_sends_heartbeat_on_cadence(self) -> None:
        connection = _FakeConnection()
        config = MavlinkClientConfig(
            connection="udpout:127.0.0.1:14550",
            heartbeat_rate_hz=1.0,
        )
        backend = MavlinkClientBackend(config, connection_factory=lambda _config: connection)

        with backend:
            backend.tick(now=1.0, timestamp_us=100)
            backend.tick(now=1.5, timestamp_us=200)
            backend.tick(now=2.0, timestamp_us=300)

        self.assertEqual(
            connection.mav.heartbeat_calls,
            [
                (6, 8, 0, 0, 4),
                (6, 8, 0, 0, 4),
            ],
        )

    def test_server_heartbeat_timeout_starts_from_first_tick(self) -> None:
        connection = _FakeConnection()
        config = MavlinkClientConfig(
            connection="udpout:127.0.0.1:14550",
            server_heartbeat_timeout_s=1.0,
        )
        backend = MavlinkClientBackend(config, connection_factory=lambda _config: connection)

        with backend:
            self.assertEqual(backend.tick(now=1.0, timestamp_us=100), [])
            events = backend.tick(now=2.0, timestamp_us=200)
            later_events = backend.tick(now=3.0, timestamp_us=300)

        self.assertEqual(
            events,
            [KeepAliveEvent(kind="timeout", message="mavlink server heartbeat timed out")],
        )
        self.assertEqual(later_events, [])

    def test_matching_server_heartbeat_recovers_after_timeout(self) -> None:
        connection = _FakeConnection()
        config = MavlinkClientConfig(
            connection="udpout:127.0.0.1:14550",
            server_heartbeat_timeout_s=1.0,
            server_heartbeat_source_system=2,
            server_heartbeat_source_component=3,
        )
        backend = MavlinkClientBackend(config, connection_factory=lambda _config: connection)

        with backend:
            backend.tick(now=1.0, timestamp_us=100)
            timeout_events = backend.tick(now=2.0, timestamp_us=200)
            connection.messages.append(_FakeMessage(source_system=2, source_component=3))
            recovery_events = backend.tick(now=2.5, timestamp_us=300)

        self.assertEqual(
            timeout_events,
            [KeepAliveEvent(kind="timeout", message="mavlink server heartbeat timed out")],
        )
        self.assertEqual(recovery_events, [KeepAliveEvent(kind="healthy")])

    def test_first_matching_server_heartbeat_reports_healthy(self) -> None:
        connection = _FakeConnection()
        connection.messages.append(_FakeMessage(source_system=2, source_component=3))
        config = MavlinkClientConfig(
            connection="udpout:127.0.0.1:14550",
            server_heartbeat_timeout_s=1.0,
            server_heartbeat_source_system=2,
            server_heartbeat_source_component=3,
        )
        backend = MavlinkClientBackend(config, connection_factory=lambda _config: connection)

        with backend:
            events = backend.tick(now=1.0, timestamp_us=100)
            later_events = backend.tick(now=1.5, timestamp_us=200)

        self.assertEqual(events, [KeepAliveEvent(kind="healthy")])
        self.assertEqual(later_events, [])

    def test_non_matching_server_heartbeat_does_not_prevent_timeout(self) -> None:
        connection = _FakeConnection()
        config = MavlinkClientConfig(
            connection="udpout:127.0.0.1:14550",
            server_heartbeat_timeout_s=1.0,
            server_heartbeat_source_system=2,
            server_heartbeat_source_component=3,
        )
        backend = MavlinkClientBackend(config, connection_factory=lambda _config: connection)

        with backend:
            backend.tick(now=1.0, timestamp_us=100)
            connection.messages.append(_FakeMessage(source_system=2, source_component=4))
            events = backend.tick(now=2.0, timestamp_us=200)

        self.assertEqual(
            events,
            [KeepAliveEvent(kind="timeout", message="mavlink server heartbeat timed out")],
        )
        self.assertEqual(
            connection.recv_calls[-1],
            {"type": ["HEARTBEAT"], "blocking": False},
        )


if __name__ == "__main__":
    unittest.main()
