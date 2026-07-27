import unittest

from bt_joy.mavlink.rc_override import (
    RC_CHANNEL_RELEASE_EXTENDED,
    build_rc_override_channels,
)


class MavlinkRcOverrideTest(unittest.TestCase):
    def test_pads_to_default_eighteen_channels_with_zero(self) -> None:
        values = build_rc_override_channels([1000, 1500, 2000])

        self.assertEqual(values[:3], [1000, 1500, 2000])
        self.assertEqual(len(values), 18)
        self.assertEqual(values[3:], [0] * 15)

    def test_clamps_pwm_values(self) -> None:
        values = build_rc_override_channels([900, 1500, 2100], channel_count=3)

        self.assertEqual(values, [1000, 1500, 2000])

    def test_release_semantics_differ_after_channel_eight(self) -> None:
        values = build_rc_override_channels(
            [1500] * 10,
            channel_count=10,
            released_channels={8, 9},
        )

        self.assertEqual(values[7], 0)
        self.assertEqual(values[8], RC_CHANNEL_RELEASE_EXTENDED)

    def test_rejects_more_than_eighteen_channels(self) -> None:
        with self.assertRaisesRegex(ValueError, "at most 18"):
            build_rc_override_channels([], channel_count=19)


if __name__ == "__main__":
    unittest.main()
