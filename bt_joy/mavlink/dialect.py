"""Shared pymavlink dialect configuration helpers."""

from __future__ import annotations

import os
from typing import Any


def configure_mavlink2_dialect(mavutil: Any, dialect: str = "common") -> None:
    """Configure pymavlink to use a MAVLink 2 dialect.

    pymavlink selects MAVLink 1 unless ``MAVLINK20`` is set before
    ``set_dialect`` runs. RC_CHANNELS_OVERRIDE exposes channels 9-18 only in
    the MAVLink 2 generated message API.
    """

    os.environ["MAVLINK20"] = "1"
    mavutil.set_dialect(dialect)
