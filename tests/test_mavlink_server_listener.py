import unittest

from bt_joy.server.mavlink.models import (
    CommunicationResumedEvent,
    CommunicationTimeoutStage,
    MavlinkServerConfig,
    NoCommunicationEvent,
    RcChannelsOverrideEvent,
)
from bt_joy.server.mavlink.listener import MavlinkServerListener


class _FakeClock:
    def __init__(self, values: list[float]) -> None:
        self.values = values

    def monotonic(self) -> float:
        if len(self.values) > 1:
            return self.values.pop(0)
        return self.values[0]


class _FakeMav:
    def __init__(self) -> None:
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

    def heartbeat_send(self, *args) -> None:
        self.heartbeat_calls.append(args)


class _FakeConnection:
    def __init__(self, messages=None, interrupt: bool = False) -> None:
        self.messages = list(messages or [])
        self.interrupt = interrupt
        self.mav = _FakeMav()
        self.recv_calls = []
        self.closed = False

    def recv_match(self, **kwargs):
        self.recv_calls.append(kwargs)
        if self.interrupt:
            raise KeyboardInterrupt
        if self.messages:
            return self.messages.pop(0)
        return None

    def close(self) -> None:
        self.closed = True


class _FakeMessage:
    def __init__(
        self,
        message_type: str,
        source_system: int = 255,
        source_component: int = 0,
        target_system: int = 1,
        target_component: int = 1,
        channels: list[int] | None = None,
    ) -> None:
        self._message_type = message_type
        self._source_system = source_system
        self._source_component = source_component
        self.target_system = target_system
        self.target_component = target_component
        for index, value in enumerate(channels or [1500] * 18, start=1):
            setattr(self, f"chan{index}_raw", value)

    def get_type(self) -> str:
        return self._message_type

    def get_srcSystem(self) -> int:
        return self._source_system

    def get_srcComponent(self) -> int:
        return self._source_component


class MavlinkServerListenerTest(unittest.TestCase):
    def test_rc_override_message_invokes_rc_callback_with_namedtuple(self) -> None:
        rc_events: list[RcChannelsOverrideEvent] = []
        connection = _FakeConnection(
            [
                _FakeMessage(
                    "RC_CHANNELS_OVERRIDE",
                    source_system=42,
                    source_component=7,
                    target_system=2,
                    target_component=3,
                    channels=[1000, 1500, 2000] + [65535] * 15,
                )
            ]
        )
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(channel_count=18),
            on_rc_channels_override=rc_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0]),
        )

        with listener:
            listener.process_once()

        self.assertEqual(len(rc_events), 1)
        self.assertEqual(rc_events[0].channels[:3], (1000, 1500, 2000))
        self.assertEqual(rc_events[0].target_system, 2)
        self.assertEqual(rc_events[0].target_component, 3)
        self.assertEqual(rc_events[0].source_system, 42)
        self.assertEqual(rc_events[0].source_component, 7)
        self.assertEqual(rc_events[0].received_at, 10.0)

    def test_rc_override_missing_channels_are_zero_padded(self) -> None:
        rc_events: list[RcChannelsOverrideEvent] = []
        connection = _FakeConnection(
            [_FakeMessage("RC_CHANNELS_OVERRIDE", channels=[1000, 1500, 2000])]
        )
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(channel_count=18),
            on_rc_channels_override=rc_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0]),
        )

        with listener:
            listener.process_once()

        self.assertEqual(rc_events[0].channels[:3], (1000, 1500, 2000))
        self.assertEqual(rc_events[0].channels[3:], (0,) * 15)

    def test_heartbeat_message_does_not_start_timeout_without_rc_event(self) -> None:
        rc_events: list[RcChannelsOverrideEvent] = []
        timeout_events: list[NoCommunicationEvent] = []
        connection = _FakeConnection([_FakeMessage("HEARTBEAT"), None, None])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=5.0,
            ),
            on_rc_channels_override=rc_events.append,
            on_no_communication=timeout_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 11.0, 12.0]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(rc_events, [])
        self.assertEqual(timeout_events, [])

    def test_heartbeat_message_does_not_refresh_rc_timeout(self) -> None:
        timeout_events: list[NoCommunicationEvent] = []
        connection = _FakeConnection(
            [_FakeMessage("RC_CHANNELS_OVERRIDE"), _FakeMessage("HEARTBEAT"), None]
        )
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=5.0,
            ),
            on_no_communication=timeout_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 10.5, 11.0]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(
            timeout_events,
            [
                NoCommunicationEvent(
                    last_seen_at=10.0,
                    timeout_s=1.0,
                    detected_at=11.0,
                    stage=CommunicationTimeoutStage.STAGE1,
                )
            ],
        )

    def test_stage1_timeout_fires_once_per_outage(self) -> None:
        timeout_events: list[NoCommunicationEvent] = []
        connection = _FakeConnection([_FakeMessage("RC_CHANNELS_OVERRIDE"), None, None])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=5.0,
            ),
            on_no_communication=timeout_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 11.0, 12.0]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(
            timeout_events,
            [
                NoCommunicationEvent(
                    last_seen_at=10.0,
                    timeout_s=1.0,
                    detected_at=11.0,
                    stage=CommunicationTimeoutStage.STAGE1,
                )
            ],
        )

    def test_stage2_timeout_fires_after_stage1(self) -> None:
        timeout_events: list[NoCommunicationEvent] = []
        connection = _FakeConnection([_FakeMessage("RC_CHANNELS_OVERRIDE"), None, None, None])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=2.0,
            ),
            on_no_communication=timeout_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 11.0, 11.5, 12.0]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(
            timeout_events,
            [
                NoCommunicationEvent(
                    last_seen_at=10.0,
                    timeout_s=1.0,
                    detected_at=11.0,
                    stage=CommunicationTimeoutStage.STAGE1,
                ),
                NoCommunicationEvent(
                    last_seen_at=10.0,
                    timeout_s=2.0,
                    detected_at=12.0,
                    stage=CommunicationTimeoutStage.STAGE2,
                ),
            ],
        )

    def test_stage1_fires_before_stage2_when_first_timeout_check_is_late(self) -> None:
        timeout_events: list[NoCommunicationEvent] = []
        connection = _FakeConnection([_FakeMessage("RC_CHANNELS_OVERRIDE"), None, None])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=2.0,
            ),
            on_no_communication=timeout_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 12.5, 12.6]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(
            [event.stage for event in timeout_events],
            [CommunicationTimeoutStage.STAGE1, CommunicationTimeoutStage.STAGE2],
        )

    def test_resume_fires_once_after_timeout(self) -> None:
        resume_events: list[CommunicationResumedEvent] = []
        connection = _FakeConnection(
            [_FakeMessage("RC_CHANNELS_OVERRIDE"), None, _FakeMessage("RC_CHANNELS_OVERRIDE")]
        )
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=5.0,
            ),
            on_communication_resumed=resume_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 11.0, 11.5]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(
            resume_events,
            [
                CommunicationResumedEvent(
                    last_seen_at=10.0,
                    resumed_at=11.5,
                    previous_stage=CommunicationTimeoutStage.STAGE1,
                )
            ],
        )

    def test_resume_after_stage2_reports_stage2(self) -> None:
        resume_events: list[CommunicationResumedEvent] = []
        connection = _FakeConnection(
            [_FakeMessage("RC_CHANNELS_OVERRIDE"), None, None, _FakeMessage("RC_CHANNELS_OVERRIDE")]
        )
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=2.0,
            ),
            on_communication_resumed=resume_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 11.0, 12.0, 12.5]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(resume_events[0].previous_stage, CommunicationTimeoutStage.STAGE2)

    def test_heartbeat_after_timeout_does_not_resume_rc_communication(self) -> None:
        resume_events: list[CommunicationResumedEvent] = []
        connection = _FakeConnection(
            [_FakeMessage("RC_CHANNELS_OVERRIDE"), None, _FakeMessage("HEARTBEAT")]
        )
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=5.0,
            ),
            on_communication_resumed=resume_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 11.0, 11.5]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(resume_events, [])

    def test_resume_does_not_fire_before_timeout(self) -> None:
        resume_events: list[CommunicationResumedEvent] = []
        connection = _FakeConnection([_FakeMessage("HEARTBEAT"), _FakeMessage("HEARTBEAT")])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=5.0,
            ),
            on_communication_resumed=resume_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 10.5]),
        )

        with listener:
            listener.process_once()
            listener.process_once()

        self.assertEqual(resume_events, [])

    def test_communication_recovery_allows_future_timeout_event(self) -> None:
        timeout_events: list[NoCommunicationEvent] = []
        connection = _FakeConnection(
            [
                _FakeMessage("RC_CHANNELS_OVERRIDE"),
                None,
                _FakeMessage("RC_CHANNELS_OVERRIDE"),
                None,
            ]
        )
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(
                communication_timeout_stage1_s=1.0,
                communication_timeout_stage2_s=5.0,
            ),
            on_no_communication=timeout_events.append,
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 11.0, 11.5, 12.5]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(len(timeout_events), 2)
        self.assertEqual(timeout_events[0].last_seen_at, 10.0)
        self.assertEqual(timeout_events[1].last_seen_at, 11.5)

    def test_heartbeat_starts_after_first_valid_client_message(self) -> None:
        connection = _FakeConnection([None, _FakeMessage("HEARTBEAT")])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(heartbeat_rate_hz=1.0),
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 10.1]),
        )

        with listener:
            listener.process_once()
            listener.process_once()

        self.assertEqual(connection.mav.heartbeat_calls, [(6, 8, 0, 0, 4)])

    def test_heartbeat_obeys_configured_cadence_after_connection(self) -> None:
        connection = _FakeConnection([_FakeMessage("HEARTBEAT"), None, None])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(heartbeat_rate_hz=1.0),
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0, 10.5, 11.0]),
        )

        with listener:
            listener.process_once()
            listener.process_once()
            listener.process_once()

        self.assertEqual(
            connection.mav.heartbeat_calls,
            [
                (6, 8, 0, 0, 4),
                (6, 8, 0, 0, 4),
            ],
        )

    def test_run_forever_can_be_stopped_by_callback(self) -> None:
        rc_events: list[RcChannelsOverrideEvent] = []
        connection = _FakeConnection([_FakeMessage("RC_CHANNELS_OVERRIDE")])
        listener = MavlinkServerListener(
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0]),
        )
        listener.on_rc_channels_override = lambda event: (
            rc_events.append(event),
            listener.stop(),
        )

        listener.run_forever()

        self.assertEqual(len(rc_events), 1)
        self.assertTrue(connection.closed)

    def test_run_forever_closes_connection_on_keyboard_interrupt(self) -> None:
        connection = _FakeConnection(interrupt=True)
        listener = MavlinkServerListener(
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0]),
        )

        listener.run_forever()

        self.assertTrue(connection.closed)

    def test_recv_match_uses_configured_message_types_and_timeout(self) -> None:
        connection = _FakeConnection([None])
        listener = MavlinkServerListener(
            config=MavlinkServerConfig(receive_timeout_s=0.25),
            connection_factory=lambda _config: connection,
            clock=_FakeClock([10.0]),
        )

        with listener:
            listener.process_once()

        self.assertEqual(
            connection.recv_calls[0],
            {
                "type": ["RC_CHANNELS_OVERRIDE", "HEARTBEAT"],
                "blocking": True,
                "timeout": 0.25,
            },
        )

    def test_legacy_mavlink_server_import_resolves_listener(self) -> None:
        from bt_joy.mavlink.server import MavlinkServerListener as LegacyListener

        self.assertIs(LegacyListener, MavlinkServerListener)


if __name__ == "__main__":
    unittest.main()
