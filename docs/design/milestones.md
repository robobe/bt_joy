# Client Redesign Milestones

This document tracks implementation milestones for the joystick client redesign
described in `bt_joy/docs/design.md` and `bt_joy/docs/client_requiremnt.md`.

## Milestone 1: Start New Client Design

Status: complete

Goal: reset the client package to the new CLI and configuration-loading
structure before reimplementing runtime behavior.

Scope:

- Remove the existing client runtime implementation files.
- Keep `bt_joy/bt_joy/client/calibrate.py` for later migration.
- Create a basic `main.py` entrypoint.
- Create a basic `cli.py` command layer.
- Create a basic YAML configuration loader.
- Add the redesigned command names: `version`, `dump_config`, `run`, `show`, and
  `calibration`.
- Implement `version`.
- Implement YAML loading for `dump_config`.
- Implement `dump_config` so it prints the loaded client YAML configuration.

Out of scope:

- Joystick input adapters.
- Channel mapping runtime.
- UDP packet transport.
- Keep alive runtime.
- Alerts and notification publishing.
- Calibration rewiring.

Completion criteria:

- `bt-joy version` prints the package version.
- `bt-joy dump_config` prints the packaged default YAML configuration.
- `bt-joy dump_config -c <path>` prints the requested YAML configuration.
- Unimplemented commands fail clearly with a milestone 1 message.

## Milestone 1.5: CLI Parses Only, Main Dispatches Commands

Status: complete

Goal: align the reset client package with `AGENTS.md` and `design.md` by
separating CLI parsing, command dispatch, raw YAML loading, config validation,
and command execution.

Scope:

- Keep `cli.py` as a parser that returns `CliOptions` only.
- Make `main.py` the only command dispatcher and application wiring layer.
- Add dataclass models for CLI options, raw YAML config, validated client
  config, channel config, and joystick state.
- Add a YAML loader that has no Click dependency.
- Add a config builder that merges YAML with CLI overrides and validates the
  resulting runtime config.
- Add one command module per command for `version`, `dump_config`, and
  milestone placeholders.
- Keep Click imports and Click errors isolated to `cli.py`.
- Load raw YAML and build `ClientConfig` in `main.py` before dispatching
  config-backed commands.
- Add protocol definitions for future joystick input, packet transport, clock,
  and notification adapters.
- Keep runtime, show, and calibration wiring out of scope.

Completion criteria:

- `bt-joy version` prints the package version.
- `bt-joy dump_config` prints validated effective config using design field
  names.
- CLI parser tests prove parsing does not load YAML or execute command logic.
- Main dispatch tests prove command selection and config wiring happen in
  `main.py`.
- Static tests prove Click is only used in `cli.py`.
- Client modules have concise responsibility docstrings and import cleanly.


## Milestone 2: Refactor calibration

Status: complete

Goal: refactor calibration module to create config and mapping yaml for connect hardware support -d argument with default to /dev/inputs/js0

- Add the command dispatch to main.py
- Check support for -d option in cli.py
- update design.md for command supported argument
- add option -o as output folder default `output` subfolder
- Check support for -o option in cli.py
- update design.md for command supported argument
- Add Linux joystick adapter for calibration hardware access
- Convert calibration command failures to command errors
- Add tests for calibration CLI parsing, dispatch, command output, joystick adapter errors, and generated YAML output

## Milestone 3: Show command

Status: complete

Goal: implement the local show command that displays joystick input on the left
and mapped channel output on the right, printing only changed snapshots and
highlighting changed values in yellow.

Scope:

- Add mapping YAML loading into `ChannelConfig` records.
- Add pure mapping logic from `JoystickState` to channel output values.
- Resolve relative mapping paths from the client config file directory.
- Implement `command_show.py` using `JoystickReader`, `MappingLoader`, and the
  pure mapper.
- Print the first snapshot and then only changed snapshots.
- Highlight changed joystick and mapping values with ANSI yellow.
- Document show behavior in `design.md` and `client_requiremnt.md`.

Completion criteria:

- `bt-joy show -c <client.yaml>` opens joystick input and loads mapping config.
- Show output uses `joystick ... | mapping ...` format.
- Repeated identical snapshots are not printed.
- Changed values are highlighted in yellow.
- Mapping uses configured input and output ranges without fixed global clamp.
- Tests cover mapping load/map behavior, changed-only output, yellow highlight,
  and relative mapping path resolution.

## Milestone 4: Run command

Status: active

Goal: implement the live joystick sender that reads joystick input, maps channel
output, sends UDP joystick frames, handles keep alive, and publishes runtime
health alerts.

Scope:

- Implement `command_run.py` as the owner of run command execution and output.
- Load mapping YAML before runtime startup.
- Open joystick input through `JoystickReader`.
- Open a nonblocking UDP transport to `server_host:server_port`.
- Add a testable client application loop that polls at `poll_rate_hz`.
- Send one joystick frame per poll tick after successful read and mapping.
- Increment joystick frame sequence only after successful send.
- Send keep alive requests at `keep_alive_rate_hz`.
- Increment keep alive sequence after each send attempt.
- Track pending keep alive requests until valid response or timeout.
- Publish/log `joystick.disconnected`, `joystick.no_server`, and
  `joystick.high_latency` health events.
- Retry joystick open/read failures instead of exiting the process.

Completion criteria:

- `bt-joy run -c <client.yaml>` loads client config and mapping config.
- Runtime tests use fake joystick, fake UDP transport, and fake clock.
- UDP send failures do not stop the loop.
- Keep alive responses are validated against pending sequence and timestamp.
- Timeout and high-latency keep alive events publish alerts.
- Click remains isolated to `cli.py`.

## Milestone 5: Server Event Handler Adapter

Status: planned

Goal: listen for server adapter event stream packets during `bt-joy run` and
dispatch decoded events to a configured client handler. The default handler
prints events to stdout.

Scope:

- Add protocol detection and parsing for adapter event packets on the client
  receive path.
- Extend `ClientApplication._process_keepalive` or split it into general inbound
  UDP packet processing.
- Add a `PluginHandler` protocol for decoded server adapter events.
- Add YAML config for `server_event_handler` with `module` and `config`, while
  keeping the legacy `server_events_stdout` string alias compatible.
- Add a runtime plugin loader for standalone `.py` files.
- Require each plugin module to expose a no-argument `register()` function that
  returns a plugin handler class.
- Add a built-in `server_events_stdout` plugin that prints:
  `server_event seq=<sequence> timestamp_us=<timestamp_us> name=<name> payload=<payload_json>`.
- Keep existing keep alive response behavior unchanged.
- Drop malformed server event packets with warning logs.

Out of scope:

- GUI display.
- Alert publishing for server adapter events.
- Persistence or event history commands.
- Acknowledgement, retries, or delivery guarantees for event stream packets.

Completion criteria:

- Runtime tests prove keep alive responses still work.
- Runtime tests prove valid adapter event packets are decoded and passed to the
  configured handler.
- Loader tests prove the default stdout plugin loads, non-local plugins are
  rejected, and invalid plugin class contracts fail clearly.
- Runtime tests prove malformed adapter event packets are dropped without
  stopping the run loop.
- Client continues to ignore unrelated packet types.
