# Thin `run_mavlink` Server Wrapper

## Summary

Add a new `bt-joy-server run_mavlink` command that wraps the existing importable `MavlinkServerListener`. It prints received RC override channels and timeout events when no configured MAVLink communication is received. Configuration comes only from server YAML, with no MAVLink-specific CLI override options.

## Key Changes

- Add `bt-joy-server run_mavlink -c server.yaml`.
- Add `CommandName.RUN_MAVLINK = "run_mavlink"` and include it in config-backed commands.
- Add YAML-only `mavlink_listener` config with connection, source IDs, heartbeat rate, communication timeout, receive timeout, and channel count.
- Add `bt_joy/server/commands/run_mavlink.py` to construct `MavlinkServerListener` and print RC/timeout events.
- Keep existing listener timeout behavior: valid `RC_CHANNELS_OVERRIDE` or `HEARTBEAT` refreshes communication.

## Test Plan

- CLI parser test for `run_mavlink -c server.yaml`.
- Config builder tests for YAML `mavlink_listener`, defaults, and invalid values.
- Main dispatch test verifies `run_mavlink` calls `bt_joy.server.commands.run_mavlink.execute`.
- Command wrapper test with fake listener verifies callbacks print RC and timeout lines.
- Missing dependency/runtime error test verifies `CommandError`.
- Full suite: `PYTHONPATH=. pytest -q`.

## Assumptions

- Output format is human-readable text, not JSON.
- MAVLink listener configuration is YAML-only.
- Timeout uses existing listener communication semantics: RC override or heartbeat counts as communication.
