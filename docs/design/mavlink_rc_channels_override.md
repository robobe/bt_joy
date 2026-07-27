# Client-Only MAVLink RC_CHANNELS_OVERRIDE Refactor

## Summary

Add client-selectable output backends and make `mavlink` the default backend. The current bt_joy UDP behavior remains available through an explicit `udp` backend. Server behavior is left unchanged for this refactor.

References:

- https://mavlink.io/en/messages/common.html#RC_CHANNELS_OVERRIDE
- https://mavlink.io/en/messages/common.html#HEARTBEAT
- https://mavlink.io/en/mavgen_python/#setting-up-a-connection

## Files And Folders

Add:

```text
bt_joy/client/backends/
  __init__.py
  loader.py
  udp.py
  mavlink.py

bt_joy/mavlink/
  __init__.py
  dialect.py
  models.py
  rc_override.py
  heartbeat.py

bt_joy/udp/
  __init__.py
  protocol.py
  transport.py

tests/test_client_backend_loader.py
tests/test_client_mavlink_backend.py
tests/test_mavlink_rc_override.py
tests/test_udp_protocol_compat.py
```

Update:

```text
bt_joy/protocol.py
bt_joy/client/models.py
bt_joy/client/config_builder.py
bt_joy/client/client_app.py
bt_joy/client/command_run.py
bt_joy/client/default.yaml
examples/default.yaml
pyproject.toml
```

Do not change server behavior, server config, or server adapters in this refactor.

## Key Changes

- Add validated backend config and use `mavlink` as the default client backend.
- Keep UDP available explicitly with `backend.type: udp`.
- Keep legacy top-level `server_host` and `server_port` accepted as a compatibility shortcut for UDP.
- Add a backend loader so `command_run.py` does not import concrete UDP or MAVLink implementations directly.
- Move UDP-specific protocol and transport code into `bt_joy/udp`, leaving `bt_joy/protocol.py` and `bt_joy/client/udp_transport.py` as compatibility shims.
- Add direct MAVLink output using optional `pymavlink`, sending `RC_CHANNELS_OVERRIDE` and periodic GCS heartbeat.
- Force pymavlink to use a MAVLink 2 `common` dialect before opening MAVLink connections so `RC_CHANNELS_OVERRIDE` exposes all 18 channel fields.
- Send all configured MAVLink RC override fields, defaulting to 18 channels. Missing/unmapped channels are padded with `0`.
- Poll incoming MAVLink `HEARTBEAT` messages in the client backend and report `joystick.no_server` when the configured server heartbeat source stops sending for `keep_alive_timeout_sec`.
- Keep RC override target IDs separate from heartbeat source IDs with `server_heartbeat_source_system` and `server_heartbeat_source_component`.

## Test Plan

- Test config builder defaults to `mavlink`.
- Test explicit `udp`, explicit `mavlink`, legacy UDP fields, invalid backend type, and invalid MAVLink config.
- Test backend loader creates the right backend and reports a clear error when `pymavlink` is missing.
- Test MAVLink RC override conversion for zero padding, clamping, 8-channel and 18-channel output, and release semantics.
- Test MAVLink backend with a fake pymavlink connection for `rc_channels_override_send` arguments, heartbeat cadence, server heartbeat timeout, source filtering, and recovery.
- Test MAVLink timeout and recovery events reuse the existing client no-server alert path.
- Test `bt_joy/protocol.py` compatibility shim still supports existing imports.
- Run `pytest`.

## Assumptions

- `mavlink` is the default backend for new/default config.
- MAVLink output uses 18 fields by default and pads unset channels with `0`.
- MAVLink client server timeout starts from client startup and only matching server heartbeat clears it.
- `keep_alive_timeout_sec` controls MAVLink server heartbeat timeout.
- Existing UDP client/server behavior remains supported through explicit `backend.type: udp`.
- Server code is intentionally untouched except for compatibility through `bt_joy/protocol.py`.
