# Server Redesign Milestones

This document tracks implementation milestones for the joystick server redesign
described in `bt_joy/docs/design_server.md`.

## Milestone 1: Start New Server Design

Status: complete

Goal: create the new server CLI and configuration-loading structure before
implementing UDP runtime, stream monitoring, adapter dispatch, failsafe
handling, or status packet publishing.

Scope:

- Create a basic server `main.py` entrypoint.
- Create a basic server `cli.py` command parser.
- Add the server command names: `version`, `dump_config`, and `run`.
- Implement `version`.
- Implement YAML loading for server config.
- Implement `dump_config` so it prints the loaded or effective server YAML
  configuration.
- Add placeholder behavior for unimplemented `run`.

Out of scope:

- UDP receive loop.
- Packet parsing and keep alive responses.
- Stream monitor and failsafe transitions.
- Controller dispatch.
- Adapter loading and adapter callbacks.
- Async status packet publishing.

Completion criteria:

- `bt-joy-server version` prints the package version.
- `bt-joy-server dump_config -c <path>` prints the requested server YAML
  configuration.
- `bt-joy-server dump_config` prints the built-in default server configuration.
- `bt-joy-server run` fails clearly with a milestone 1 placeholder message.
- The milestone uses `dump_config`, matching `bt_joy/docs/design_server.md`.

Test plan:

- CLI parsing recognizes `version`, `dump_config`, and `run`.
- `version` output uses the package version.
- `dump_config` loads YAML from `-c`.
- Invalid or missing config files fail clearly.
- `run` remains a placeholder during milestone 1.

## Milestone 2: Run UDP Server Without Adapters

Status: complete

Goal: implement the server `run` command UDP/runtime foundation before adding
real output adapters.

Scope:

- Implement `bt-joy-server run` using validated `ServerConfig`.
- Bind UDP to `server.bind_host:server.bind_port`.
- Use `server.receive_timeout_s` as the socket receive timeout.
- Decode joystick packets with `bt_joy.protocol.unpack_frame`.
- Decode keep alive requests with `bt_joy.protocol.unpack_keepalive_request`.
- Echo keep alive responses with `bt_joy.protocol.pack_keepalive_response`.
- Track the latest client UDP address after valid client packets.
- Track latest joystick and keep alive timestamps.
- Add stream monitor behavior for `joystick_timeout_s` and
  `keep_alive_timeout_s`.
- Use an internal no-op sink for milestone 2 that logs/drops joystick channel
  writes and failsafe transitions without loading adapters.

Out of scope:

- Dynamic adapter loading.
- MSP, mock, or user adapter implementations.
- Calling real `ServerOutputAdapter` implementations.
- Async status packet publishing.
- Adapter-originated `drain_events`.
- MSP, Crossfire, or consumer transport work.

Completion criteria:

- `bt-joy-server run` opens a UDP socket using default config or `-c`.
- CLI overrides `-a`, `-p`, and `-t` affect bind host, bind port, and joystick
  timeout.
- Valid joystick packets are parsed and recorded by the no-op sink.
- Invalid joystick packets are logged and dropped without stopping the server.
- Valid keep alive requests receive valid keep alive responses.
- Invalid keep alive packets are logged and dropped without stopping the server.
- Stream monitor enters joystick-stale state when joystick packets stop after
  timeout.
- Stream monitor enters full-stream-stale state when both joystick and keep
  alive are stale.
- `KeyboardInterrupt` exits cleanly.

Test plan:

- Run command wiring tests prove config defaults and CLI overrides are passed to
  the UDP runtime.
- Server application tests cover valid joystick packets, keep alive responses,
  invalid datagram handling, stream timeout transitions, stream recovery, and
  clean interrupt shutdown.
- Existing milestone 1 tests and legacy `bt-joy-msp-server` tests still pass.

## Milestone 3: Load Local Mock Adapter

Status: complete

Goal: introduce the first real server adapter path while keeping adapter scope
limited to a built-in mock adapter.

Scope:

- Add a local mock adapter under `bt_joy.server.adapters`.
- Load configured local adapters before starting the UDP runtime.
- Require every loaded adapter to implement `name()` and `version()` in
  addition to the server output callbacks from `design_server.md`.
- Log loaded adapter name and version during `bt-joy-server run` startup.
- Replace the milestone 2 no-op sink with the loaded mock adapter.
- Fail startup clearly if adapter loading, adapter construction, required
  method validation, or `startup_check` fails.

Out of scope:

- External user adapter loading.
- MSP or Crossfire adapter migration into the redesigned server path.
- Async status packet publishing.
- Adapter-originated event handling beyond preserving `drain_events`.

Completion criteria:

- Default config loads `bt_joy.server.adapters.mock`.
- `bt-joy-server run` starts with the local mock adapter and passes runtime
  callbacks to it.
- The startup banner logs server version and loaded adapter name/version.
- Missing, non-local, or invalid adapter modules raise a clear error before the
  UDP socket loop starts.
- The mock adapter records/logs channel writes, failsafe transitions, ticks, and
  returns an empty event list.

Test plan:

- Mock adapter tests prove it implements the required contract, including
  `name()` and `version()`.
- Adapter loader tests cover successful mock loading and failures for non-local,
  missing, or invalid modules.
- Command-run tests prove adapter loading occurs before the UDP runtime starts
  and failures prevent socket creation.
- Server application tests continue to pass with injected fake adapters.
- Existing milestone 1, milestone 2, and legacy `bt-joy-msp-server` tests still
  pass.
