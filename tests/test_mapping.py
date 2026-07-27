import tempfile
import unittest
from pathlib import Path

from bt_joy.client.mapping.loader import MappingLoadError, MappingLoader, parse_mapping
from bt_joy.client.mapping.mapper import map_channels
from bt_joy.client.config.models import JoystickState


class MappingTest(unittest.TestCase):
    def test_loader_parses_axis_button_and_constant_channels(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            mapping_path = Path(temp_dir) / "mapping.yaml"
            mapping_path.write_text(
                "\n".join(
                    [
                        "channels:",
                        "  - name: roll",
                        "    source: axis",
                        "    index: 0",
                        "  - name: arm",
                        "    source: button",
                        "    index: 1",
                        "  - name: aux",
                        "    source: constant",
                        "    value: 1600",
                    ]
                ),
                encoding="utf-8",
            )

            channels = MappingLoader().load(mapping_path)

        self.assertEqual([channel.name for channel in channels], ["roll", "arm", "aux"])

    def test_loader_rejects_invalid_mapping_root(self) -> None:
        with self.assertRaisesRegex(MappingLoadError, "mapping YAML must contain a mapping"):
            parse_mapping(["channels"])

    def test_loader_rejects_invalid_channel_source(self) -> None:
        with self.assertRaisesRegex(MappingLoadError, "mapping schema validation failed"):
            parse_mapping({"channels": [{"source": "hat"}]})

    def test_loader_rejects_missing_required_fields(self) -> None:
        with self.assertRaisesRegex(MappingLoadError, "mapping schema validation failed"):
            parse_mapping({"channels": [{"source": "axis"}]})
        with self.assertRaisesRegex(MappingLoadError, "mapping schema validation failed"):
            parse_mapping({"channels": [{"source": "constant"}]})

    def test_missing_joystick_mapping_defaults_to_custom(self) -> None:
        channels = parse_mapping(
            {
                "channels": [
                    {"name": "arm", "source": "button", "index": 0},
                    {"name": "roll", "source": "axis", "index": 0},
                ]
            }
        )

        self.assertEqual([channel.name for channel in channels], ["arm", "roll"])

    def test_custom_joystick_mapping_allows_any_channel_order(self) -> None:
        channels = parse_mapping(
            {
                "joystick_mapping": "custom",
                "channels": [
                    {"name": "arm", "source": "button", "index": 0},
                    {"name": "roll", "source": "axis", "index": 0},
                ],
            }
        )

        self.assertEqual([channel.name for channel in channels], ["arm", "roll"])

    def test_preset_joystick_mapping_accepts_expected_order(self) -> None:
        cases = {
            "AETR1234": ["roll", "pitch", "throttle", "yaw"],
            "TAER1234": ["throttle", "roll", "pitch", "yaw"],
            "RETA1234": ["yaw", "pitch", "throttle", "roll"],
        }

        for mapping_name, names in cases.items():
            with self.subTest(mapping_name=mapping_name):
                channels = parse_mapping(
                    {
                        "joystick_mapping": mapping_name,
                        "channels": [
                            {"name": name, "source": "axis", "index": index}
                            for index, name in enumerate(names)
                        ],
                    }
                )

                self.assertEqual([channel.name for channel in channels], names)

    def test_preset_joystick_mapping_rejects_wrong_order(self) -> None:
        with self.assertRaisesRegex(MappingLoadError, "expects first channels"):
            parse_mapping(
                {
                    "joystick_mapping": "AETR1234",
                    "channels": [
                        {"name": "throttle", "source": "axis", "index": 0},
                        {"name": "roll", "source": "axis", "index": 1},
                        {"name": "pitch", "source": "axis", "index": 2},
                        {"name": "yaw", "source": "axis", "index": 3},
                    ],
                }
            )

    def test_preset_joystick_mapping_rejects_too_few_channels(self) -> None:
        with self.assertRaisesRegex(MappingLoadError, "requires at least 4 channels"):
            parse_mapping(
                {
                    "joystick_mapping": "AETR1234",
                    "channels": [
                        {"name": "roll", "source": "axis", "index": 0},
                        {"name": "pitch", "source": "axis", "index": 1},
                    ],
                }
            )

    def test_loader_rejects_invalid_joystick_mapping_value(self) -> None:
        with self.assertRaisesRegex(MappingLoadError, "mapping schema validation failed"):
            parse_mapping(
                {
                    "joystick_mapping": "ETAR1234",
                    "channels": [
                        {"name": "roll", "source": "axis", "index": 0},
                    ],
                }
            )

    def test_loader_rejects_unknown_mapping_field(self) -> None:
        with self.assertRaisesRegex(MappingLoadError, "Additional properties"):
            parse_mapping({"unexpected": True, "channels": []})

    def test_maps_missing_axes_and_buttons_as_zero(self) -> None:
        channels = parse_mapping(
            {
                "channels": [
                    {"name": "roll", "source": "axis", "index": 9},
                    {"name": "arm", "source": "button", "index": 4},
                ]
            }
        )

        mapped = map_channels(JoystickState(axes=[], buttons=[]), channels)

        self.assertEqual(mapped, [1500, 1000])

    def test_maps_axis_without_fixed_global_clamp(self) -> None:
        channels = parse_mapping(
            {
                "channels": [
                    {
                        "name": "roll",
                        "source": "axis",
                        "index": 0,
                        "in_min": 0,
                        "in_max": 10,
                        "out_min": 100,
                        "out_max": 200,
                    }
                ]
            }
        )

        self.assertEqual(map_channels(JoystickState(axes=[20], buttons=[]), channels), [300])

    def test_maps_axis_deadband_in_output_units(self) -> None:
        channels = parse_mapping(
            {
                "channels": [
                    {
                        "name": "roll",
                        "source": "axis",
                        "index": 0,
                        "in_min": 0,
                        "in_max": 1000,
                        "out_min": 1000,
                        "out_max": 2000,
                        "deadband": 100,
                    }
                ]
            }
        )

        cases = {
            449: 1449,
            450: 1500,
            500: 1500,
            550: 1500,
            551: 1551,
        }

        for raw_value, expected in cases.items():
            with self.subTest(raw_value=raw_value):
                self.assertEqual(
                    map_channels(JoystickState(axes=[raw_value], buttons=[]), channels),
                    [expected],
                )

    def test_maps_axis_deadband_uses_configured_output_units(self) -> None:
        channels = parse_mapping(
            {
                "channels": [
                    {
                        "name": "roll",
                        "source": "axis",
                        "index": 0,
                        "in_min": 0,
                        "in_max": 10,
                        "out_min": 10,
                        "out_max": 20,
                        "deadband": 4,
                    }
                ]
            }
        )

        cases = {
            2: 12,
            3: 15,
            5: 15,
            7: 15,
            8: 18,
        }

        for raw_value, expected in cases.items():
            with self.subTest(raw_value=raw_value):
                self.assertEqual(
                    map_channels(JoystickState(axes=[raw_value], buttons=[]), channels),
                    [expected],
                )

    def test_rejects_equal_axis_input_range(self) -> None:
        channels = parse_mapping(
            {"channels": [{"name": "roll", "source": "axis", "index": 0, "in_min": 5, "in_max": 5}]}
        )

        with self.assertRaisesRegex(MappingLoadError, "equal in_min and in_max"):
            map_channels(JoystickState(axes=[5], buttons=[]), channels)


if __name__ == "__main__":
    unittest.main()
