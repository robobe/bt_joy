import unittest
from unittest.mock import patch

from bt_joy.client.input.joystick import JoystickOpenError
from bt_joy.client.input.joystick import JoystickReadError
from bt_joy.client.input.joystick import JoystickReader


class JoystickInputTest(unittest.TestCase):
    def test_open_raises_clear_error_when_device_is_missing(self) -> None:
        with patch("bt_joy.client.input.joystick.os.open", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(JoystickOpenError, "joystick device not found"):
                JoystickReader("/dev/input/js-missing").open()

    def test_open_raises_clear_error_when_permission_denied(self) -> None:
        with patch("bt_joy.client.input.joystick.os.open", side_effect=PermissionError):
            with self.assertRaisesRegex(JoystickOpenError, "permission denied"):
                JoystickReader("/dev/input/js0").open()

    def test_poll_raises_clear_error_when_select_fails(self) -> None:
        reader = JoystickReader("/dev/input/js0")
        reader._fd = 10

        with patch("bt_joy.client.input.joystick.select.select", side_effect=OSError("gone")):
            with self.assertRaisesRegex(JoystickReadError, "failed to poll joystick device"):
                reader.poll()

    def test_poll_raises_clear_error_when_read_fails(self) -> None:
        reader = JoystickReader("/dev/input/js0")
        reader._fd = 10

        with patch("bt_joy.client.input.joystick.select.select", return_value=([10], [], [])):
            with patch("bt_joy.client.input.joystick.os.read", side_effect=OSError("gone")):
                with self.assertRaisesRegex(JoystickReadError, "failed to read joystick device"):
                    reader.poll()

    def test_close_ignores_os_error(self) -> None:
        reader = JoystickReader("/dev/input/js0")
        reader._fd = 10

        with patch("bt_joy.client.input.joystick.os.close", side_effect=OSError("bad fd")):
            reader.close()

        self.assertIsNone(reader._fd)


if __name__ == "__main__":
    unittest.main()
