import unittest

from bt_joy.client.runtime.keep_alive import KeepAliveService
from bt_joy.protocol import pack_keepalive_response


class KeepAliveServiceTest(unittest.TestCase):
    def test_schedules_request_and_tracks_valid_response(self) -> None:
        service = KeepAliveService(rate_hz=2.0, timeout_sec=1.0, high_latency_threshold_ms=100.0)

        request = service.next_request(now=10.0, timestamp_us=1000)
        self.assertIsNotNone(request)
        assert request is not None
        service.record_sent(request, now=10.0)

        event = service.observe_response(
            pack_keepalive_response(request.sequence, request.timestamp_us, 1100),
            now=10.050,
        )

        self.assertEqual(event.kind, "healthy")
        self.assertEqual(event.sequence, request.sequence)
        self.assertEqual(service.pending, {})

    def test_sequence_advances_after_send_attempt(self) -> None:
        service = KeepAliveService(rate_hz=1.0, timeout_sec=1.0, high_latency_threshold_ms=100.0)

        first = service.next_request(now=1.0, timestamp_us=100)
        second = service.next_request(now=2.0, timestamp_us=200)

        self.assertEqual(first.sequence, 0)
        self.assertEqual(second.sequence, 1)

    def test_rejects_mismatched_timestamp_and_keeps_pending(self) -> None:
        service = KeepAliveService(rate_hz=1.0, timeout_sec=1.0, high_latency_threshold_ms=100.0)
        request = service.next_request(now=1.0, timestamp_us=100)
        assert request is not None
        service.record_sent(request, now=1.0)

        event = service.observe_response(
            pack_keepalive_response(request.sequence, 999, 1100),
            now=1.1,
        )

        self.assertEqual(event.kind, "mismatch")
        self.assertIn(request.sequence, service.pending)

    def test_expires_pending_requests(self) -> None:
        service = KeepAliveService(rate_hz=1.0, timeout_sec=0.5, high_latency_threshold_ms=100.0)
        request = service.next_request(now=1.0, timestamp_us=100)
        assert request is not None
        service.record_sent(request, now=1.0)

        events = service.expire(now=1.5)

        self.assertEqual(events[0].kind, "timeout")
        self.assertEqual(events[0].sequence, request.sequence)
        self.assertEqual(service.pending, {})

    def test_reports_high_latency(self) -> None:
        service = KeepAliveService(rate_hz=1.0, timeout_sec=1.0, high_latency_threshold_ms=10.0)
        request = service.next_request(now=1.0, timestamp_us=100)
        assert request is not None
        service.record_sent(request, now=1.0)

        event = service.observe_response(
            pack_keepalive_response(request.sequence, request.timestamp_us, 1100),
            now=1.020,
        )

        self.assertEqual(event.kind, "high_latency")

    def test_malformed_response_is_reported(self) -> None:
        service = KeepAliveService(rate_hz=1.0, timeout_sec=1.0, high_latency_threshold_ms=100.0)

        event = service.observe_response(b"bad", now=1.0)

        self.assertEqual(event.kind, "malformed")


if __name__ == "__main__":
    unittest.main()
