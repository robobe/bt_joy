import os
import unittest
from unittest.mock import patch

from bt_joy.mavlink.dialect import configure_mavlink2_dialect


class _FakeMavutil:
    def __init__(self) -> None:
        self.dialects: list[str] = []

    def set_dialect(self, dialect: str) -> None:
        self.dialects.append(dialect)


class MavlinkDialectTest(unittest.TestCase):
    def test_configures_mavlink2_before_setting_dialect(self) -> None:
        fake_mavutil = _FakeMavutil()

        with patch.dict(os.environ, {}, clear=True):
            configure_mavlink2_dialect(fake_mavutil, "common")

            self.assertEqual(os.environ["MAVLINK20"], "1")
            self.assertEqual(fake_mavutil.dialects, ["common"])


if __name__ == "__main__":
    unittest.main()
