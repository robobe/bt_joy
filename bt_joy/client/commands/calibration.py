"""Calibration command implementation that writes generated YAML paths."""

from __future__ import annotations

from pathlib import Path

from bt_joy.client.common.errors import CommandError
from bt_joy.client.config.models import CliOptions, ClientConfig
from bt_joy.client.input.calibration import CalibrationError, run_calibration

DEFAULT_CALIBRATION_OUTPUT_DIR = Path("output")


def execute(options: CliOptions, config: ClientConfig | None = None) -> None:
    """Run joystick calibration and print generated file paths."""

    if config is None:
        raise CommandError("calibration requires client config")
    try:
        client_path, mapping_path = run_calibration(
            config,
            output_dir=options.output_dir or DEFAULT_CALIBRATION_OUTPUT_DIR,
        )
    except (CalibrationError, OSError, RuntimeError) as exc:
        raise CommandError(str(exc)) from exc

    print(f"Wrote {client_path}")
    print(f"Wrote {mapping_path}")
