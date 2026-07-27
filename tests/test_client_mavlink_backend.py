import unittest
from unittest.mock import patch

from bt_joy.client.backends.mavlink import MavlinkClientBackend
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

    def close(self) -> None:
        self.closed = True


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


if __name__ == "__main__":
    unittest.main()
