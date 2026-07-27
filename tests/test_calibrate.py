import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from bt_joy.client.input.calibration import CalibrationError
from bt_joy.client.input.calibration import detect_changed_input, is_valid_config_prefix, run_calibration
from bt_joy.client.config.models import ClientConfig, JoystickState


class FakeJoystickReader:
    states: list[JoystickState] = []
    instances: list["FakeJoystickReader"] = []

    def __init__(
        self,
        device: str,
        axis_count: int = 7,
        button_count: int = 16,
    ) -> None:
        self.device = device
        self.axis_count = axis_count
        self.button_count = button_count
        self.name = "My Joystick"
        self.polls = list(self.states)
        self.instances.append(self)

    def __enter__(self) -> "FakeJoystickReader":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def poll(self) -> JoystickState:
        return self.polls.pop(0)


class CalibrateTest(unittest.TestCase):
    def setUp(self) -> None:
        FakeJoystickReader.states = []
        FakeJoystickReader.instances = []

    def test_detect_changed_axis(self) -> None:
        detected = detect_changed_input(
            JoystickState(axes=[0, -32767], buttons=[]),
            JoystickState(axes=[0, 32767], buttons=[]),
        )

        self.assertEqual(detected, ("axis", 1, -32767, 32767))

    def test_detect_changed_button(self) -> None:
        detected = detect_changed_input(
            JoystickState(axes=[0], buttons=[0, 0]),
            JoystickState(axes=[0], buttons=[0, 1]),
        )

        self.assertEqual(detected, ("button", 1))

    def test_detect_rejects_no_change(self) -> None:
        with self.assertRaisesRegex(CalibrationError, "no joystick input changed"):
            detect_changed_input(
                JoystickState(axes=[0], buttons=[0]),
                JoystickState(axes=[0], buttons=[0]),
            )

    def test_detect_rejects_ambiguous_equal_axis_change(self) -> None:
        with self.assertRaisesRegex(CalibrationError, "multiple axis inputs changed"):
            detect_changed_input(
                JoystickState(axes=[0, 0], buttons=[]),
                JoystickState(axes=[2000, 2000], buttons=[]),
            )

    def test_config_prefix_validation_rejects_spaces_and_illegal_characters(self) -> None:
        self.assertTrue(is_valid_config_prefix("beta_fpv-1.0"))
        self.assertFalse(is_valid_config_prefix(""))
        self.assertFalse(is_valid_config_prefix("beta fpv"))
        self.assertFalse(is_valid_config_prefix("beta/fpv"))
        self.assertFalse(is_valid_config_prefix("beta:fpv"))

    def test_run_calibration_writes_client_and_mapping_yaml(self) -> None:
        FakeJoystickReader.states = [
            JoystickState(axes=[-32767, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[32767, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, -32767, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 32767, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, -32767, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 32767, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, -32767], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 32767], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 0], buttons=[1, 0]),
            JoystickState(axes=[0, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 0], buttons=[0, 1]),
        ]
        prompts = []
        messages = []
        config_names = iter(["bad name", "bad/name", "beta_fpv"])

        def input_func(prompt: str) -> str:
            prompts.append(prompt)
            if prompt == "Enter config file name: ":
                return next(config_names)
            if prompt.startswith("Enter control name "):
                return "q"
            return ""

        with tempfile.TemporaryDirectory() as temp_dir:
            config = ClientConfig(
                device_path="/dev/input/js-test",
                mapping_path="old_mapping.yaml",
                poll_rate_hz=25.0,
                server_host="192.168.1.10",
                server_port=9001,
                keep_alive_rate_hz=1.0,
                keep_alive_timeout_sec=1.0,
            )
            with patch("bt_joy.client.input.calibration.JoystickReader", FakeJoystickReader):
                client_path, mapping_path = run_calibration(
                    config,
                    Path(temp_dir),
                    input_func,
                    messages.append,
                )

            client_data = yaml.safe_load(client_path.read_text(encoding="utf-8"))
            mapping_data = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))

        self.assertEqual(FakeJoystickReader.instances[0].device, "/dev/input/js-test")
        self.assertEqual(FakeJoystickReader.instances[0].axis_count, 7)
        self.assertEqual(FakeJoystickReader.instances[0].button_count, 16)
        self.assertEqual(client_data["joystick_name"], "My Joystick")
        self.assertEqual(client_path.name, "beta_fpv.yaml")
        self.assertEqual(mapping_path.name, "beta_fpv_mapping.yaml")
        self.assertEqual(client_path.parent, Path(temp_dir))
        self.assertEqual(mapping_path.parent, Path(temp_dir))
        self.assertEqual(client_data["mapping_path"], "beta_fpv_mapping.yaml")
        self.assertEqual(client_data["poll_rate_hz"], 25.0)
        self.assertEqual(client_data["server_host"], "192.168.1.10")
        self.assertEqual(client_data["server_port"], 9001)
        self.assertEqual([channel["name"] for channel in mapping_data["channels"]], [
            "roll",
            "pitch",
            "throttle",
            "yaw",
            "arm",
            "aux2",
        ])
        self.assertEqual(mapping_data["channels"][0]["source"], "axis")
        self.assertEqual(mapping_data["channels"][0]["index"], 0)
        self.assertEqual(mapping_data["channels"][0]["deadband"], 100)
        self.assertEqual(mapping_data["channels"][4]["source"], "button")
        self.assertEqual(mapping_data["channels"][4]["index"], 0)
        self.assertEqual(prompts[:3], ["Enter config file name: "] * 3)
        self.assertIn("Put roll in minimum position", prompts[3])
        self.assertEqual(len(messages), 8)
        self.assertIn("Invalid config file name", messages[0])
        self.assertIn("Invalid config file name", messages[1])
        self.assertIn("Calibrating roll", messages[2])
        self.assertIn("\033[96m", messages[2])

    def test_run_calibration_adds_optional_extra_controls(self) -> None:
        FakeJoystickReader.states = [
            JoystickState(axes=[-32767, 0, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[32767, 0, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, -32767, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 32767, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, -32767, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 32767, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, -32767, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 32767, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 0, 0], buttons=[1, 0]),
            JoystickState(axes=[0, 0, 0, 0, 0], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 0, 0], buttons=[0, 1]),
            JoystickState(axes=[0, 0, 0, 0, -32767], buttons=[0, 0]),
            JoystickState(axes=[0, 0, 0, 0, 32767], buttons=[0, 0]),
        ]
        prompts = []
        messages = []
        extra_names = iter(["", "", "custom_aux", "q"])
        control_types = iter(["bad", "1", "2", "constant"])
        constant_values = iter(["abc", "999", "2001", "1500", "1000"])

        def input_func(prompt: str) -> str:
            prompts.append(prompt)
            if prompt == "Enter config file name: ":
                return "beta_fpv"
            if prompt.startswith("Enter control name "):
                return next(extra_names)
            if prompt == "Control type [1=control, 2=constant]: ":
                return next(control_types)
            if prompt == "Enter constant value [1000-2000]: ":
                return next(constant_values)
            return ""

        with tempfile.TemporaryDirectory() as temp_dir:
            config = ClientConfig(
                device_path="/dev/input/js-test",
                mapping_path="old_mapping.yaml",
                poll_rate_hz=25.0,
                server_host="192.168.1.10",
                server_port=9001,
                keep_alive_rate_hz=1.0,
                keep_alive_timeout_sec=1.0,
            )
            with patch("bt_joy.client.input.calibration.JoystickReader", FakeJoystickReader):
                _client_path, mapping_path = run_calibration(
                    config,
                    Path(temp_dir),
                    input_func,
                    messages.append,
                )

            mapping_data = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))

        self.assertEqual(
            [channel["name"] for channel in mapping_data["channels"]],
            ["roll", "pitch", "throttle", "yaw", "arm", "aux2", "aux3", "aux4", "custom_aux"],
        )
        self.assertEqual(mapping_data["channels"][6]["source"], "axis")
        self.assertEqual(mapping_data["channels"][6]["index"], 4)
        self.assertEqual(mapping_data["channels"][7], {"name": "aux4", "source": "constant", "value": 1500})
        self.assertEqual(
            mapping_data["channels"][8],
            {"name": "custom_aux", "source": "constant", "value": 1000},
        )
        name_prompts = [prompt for prompt in prompts if prompt.startswith("Enter control name ")]
        self.assertEqual(
            name_prompts,
            [
                "Enter control name [AUX3], or q to finish: ",
                "Enter control name [AUX4], or q to finish: ",
                "Enter control name [AUX5], or q to finish: ",
                "Enter control name [AUX6], or q to finish: ",
            ],
        )
        type_prompts = [prompt for prompt in prompts if prompt.startswith("Control type ")]
        self.assertEqual(type_prompts, ["Control type [1=control, 2=constant]: "] * 4)
        self.assertIn("Invalid control type. Use 1 for control or 2 for constant.", messages)
        self.assertEqual(
            messages.count("Invalid constant value. Use an integer from 1000 to 2000."),
            3,
        )


if __name__ == "__main__":
    unittest.main()
