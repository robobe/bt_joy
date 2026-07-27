# Client Package Refactor

## Summary

Refactor `bt_joy/client` to mirror the server package cleanup. Keep only `__init__.py`, `main.py`, and `cli.py` as top-level Python modules, while leaving packaged YAML/schema assets at the client package root. Move client responsibilities into focused subpackages without compatibility shims.

## Target Layout

```text
bt_joy/client/
  __init__.py
  main.py
  cli.py
  default.yaml
  default_mapping.yaml
  mapping.schema.json

  commands/
  common/
  config/
  runtime/
  input/
  mapping/
  notifications/
  server_events/
  backends/
  plugins/
```

## Key Changes

- Update `main.py` to import command modules from `bt_joy.client.commands`.
- Update `cli.py` to import CLI dataclasses from `bt_joy.client.config.models` and errors from `bt_joy.client.common.errors`.
- Move runtime app, clock, keepalive, alerts, and ports under `bt_joy/client/runtime/`.
- Move joystick reader and calibration under `bt_joy/client/input/`.
- Move channel mapping mapper and loader under `bt_joy/client/mapping/`.
- Move notification and server-event plugin loaders under dedicated packages.
- Keep `bt_joy/client/backends/` as the output backend package and update its imports.
- Keep YAML/schema assets at `bt_joy/client/` and keep existing packaging behavior unchanged.
- Do not keep compatibility shims for old top-level client modules.

## Test Plan

- Update existing client tests to import and patch new paths.
- Add one package-structure test asserting top-level client Python files are only `__init__.py`, `main.py`, and `cli.py`.
- Verify packaged config loading still finds `default.yaml`, `default_mapping.yaml`, and `mapping.schema.json`.
- Run targeted client tests and the full suite with `PYTHONPATH=. pytest -q`.

## Assumptions

- Top-level client cleanup applies to Python files only; YAML/schema assets stay at `bt_joy/client/`.
- Old internal imports like `bt_joy.client.models` and `bt_joy.client.command_run` intentionally stop working.
- Public CLI behavior for `bt-joy` remains unchanged.
