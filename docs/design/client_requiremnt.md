# Joystick Client Requirements

This document defines the client-side requirements derived from
`bt_joy/docs/design.md`.

## Scope

The joystick client shall read Linux joystick hardware, map raw axes and
buttons to channel values, send channel packets to a UDP server, send keep alive
requests, process keep alive echoes, and publish structured client alerts.

The client shall keep CLI parsing, YAML loading, configuration validation,
joystick input, mapping, packet encoding, UDP transport, alert monitoring,
notification publishing, calibration, and show/debug behavior separated into
testable modules.

## Commands

| Requirement ID | Requirement |
| --- | --- |
| CLI-001 | The client shall provide a `run` command that loads configuration, applies CLI overrides, reads joystick input, maps channels, sends UDP channel packets, and sends keep alive packets. |
| CLI-002 | The client shall provide a `show` command that loads configuration and displays joystick input and mapped channel output without running the full UDP control loop. |
| CLI-003 | The client shall provide a `calibration` command that learns joystick axes/buttons and writes client and mapping YAML files. |
| CLI-004 | The client shall provide a `dump_config` command that prints the validated effective configuration to stdout. |
| CLI-005 | The client shall provide a `version` command or option that prints the application version to stdout. |
| CLI-006 | The `run` command shall support CLI overrides for config path, input device path, joystick poll rate, keep alive rate, and keep alive timeout. |
| CLI-007 | The client shall provide a config-free `jtest` command that reads a joystick device and displays raw axes and buttons. |

## Configuration

| Requirement ID | Requirement |
| --- | --- |
| CFG-001 | The client shall load application configuration from YAML. |
| CFG-002 | The client shall load channel mapping from a YAML file referenced by the application configuration or CLI options. |
| CFG-003 | CLI arguments shall override YAML configuration values when provided. |
| CFG-004 | Raw CLI arguments, raw YAML data, and validated runtime configuration shall be represented as separate concepts. |
| CFG-005 | Runtime configuration shall use dataclasses or equivalent immutable structured models. |
| CFG-006 | The application configuration shall include joystick device path, mapping path, poll rate, UDP server host and port, keep alive rate, keep alive timeout, high latency threshold, notification publisher, and optional expected joystick name. |
| CFG-007 | The client shall validate configuration before starting runtime behavior. Invalid configuration shall be treated as a startup failure. |

## Channel Mapping

| Requirement ID | Requirement |
| --- | --- |
| MAP-001 | The mapping file shall be a YAML mapping with a top-level `channels` list. |
| MAP-002 | Each channel entry shall produce one output channel in file order. |
| MAP-003 | The mapper shall support `axis`, `button`, and `constant` channel sources. |
| MAP-004 | Axis and button channels shall require an `index` field. |
| MAP-005 | Constant channels shall require a `value` field. |
| MAP-006 | Missing joystick axes or buttons shall read as `0`. |
| MAP-007 | Axis channels shall support `in_min`, `in_max`, `out_min`, `out_max`, `deadband`, and `invert`. |
| MAP-008 | Axis mappings shall reject equal `in_min` and `in_max` values. |
| MAP-009 | Button channels shall support `off` and `on` output values. |
| MAP-010 | Axis channel output shall be computed by linearly mapping the configured input range to the configured output range without applying a fixed global clamp. |
| MAP-011 | Channel mappings shall be editor-validatable with `docs/mapping.schema.json`. |

## Show Command

| Requirement ID | Requirement |
| --- | --- |
| SHOW-001 | The `show` command shall open the configured joystick device and load the configured channel mapping. |
| SHOW-002 | The `show` command shall read joystick input at `poll_rate_hz`. |
| SHOW-003 | The `show` command shall print the first joystick and mapping snapshot. |
| SHOW-004 | After the first snapshot, the `show` command shall print only when joystick input or mapped channel output changes. |
| SHOW-005 | Show output shall place joystick input on the left and mapped channel output on the right. |
| SHOW-006 | Changed values shall be highlighted with ANSI yellow. |

## Jtest Command

| Requirement ID | Requirement |
| --- | --- |
| JTEST-001 | The `jtest` command shall open a joystick device without loading client YAML or mapping YAML. |
| JTEST-002 | The `jtest` command shall default to `/dev/input/js0` and support `-d`/`--device-path`. |
| JTEST-003 | The `jtest` command shall poll joystick input at 50 Hz. |
| JTEST-004 | The `jtest` command shall print the first raw joystick snapshot and then print only when axes or buttons change. |
| JTEST-005 | The `jtest` output shall split axes and buttons into separate labeled lines or sections. |
| JTEST-006 | Changed values shall be highlighted with ANSI yellow. |

## Runtime Behavior

| Requirement ID | Requirement |
| --- | --- |
| RUN-001 | The runtime loop shall poll joystick input at the configured poll rate. |
| RUN-002 | On each poll tick, the client shall map the latest joystick state to channel values. |
| RUN-003 | On each poll tick in `run` mode, the client shall encode and send one UDP channel packet. |
| RUN-004 | Channel packet sequence numbers shall increment only after successful send and wrap at `0xffffffff`. |
| RUN-005 | The client shall continue running when joystick frame send fails, logging the failure with throttling. |
| RUN-006 | If joystick input is missing, closed, or unreadable, the client shall log the unavailable state and retry after the configured reconnect interval. |
| RUN-007 | While waiting for joystick reconnect, the client shall continue keep alive processing. |

## UDP Packet Protocol

| Requirement ID | Requirement |
| --- | --- |
| PKT-001 | All UDP packets shall use little-endian binary fields. |
| PKT-002 | All UDP packets shall end with a `uint32` CRC32 computed over the packet body. |
| PKT-003 | Joystick channel packets shall use magic `BTJY` and protocol version `1`. |
| PKT-004 | Joystick channel packets shall include sequence, timestamp in microseconds, channel count, channel values, and CRC32. |
| PKT-005 | Channel packet encoding shall reject more than 255 channels. |
| PKT-006 | Keep alive request packets shall use magic `BTKA` and protocol version `1`. |
| PKT-007 | Keep alive response packets shall use magic `BTKR` and protocol version `1`. |
| PKT-008 | Keep alive requests shall include sequence and client send timestamp in microseconds. |
| PKT-009 | Keep alive responses shall echo request sequence and client timestamp, and include server receive timestamp and server delay. |

## Keep Alive

| Requirement ID | Requirement |
| --- | --- |
| KA-001 | The client shall send keep alive requests at the configured keep alive rate. |
| KA-002 | The client shall track pending keep alive requests by sequence number and client timestamp. |
| KA-003 | Keep alive sequence numbers shall increment after each send attempt and wrap at `0xffffffff`. |
| KA-004 | The client shall accept a keep alive response only when the sequence is pending. |
| KA-005 | The client shall accept a keep alive response only when the echoed client timestamp matches the pending request. |
| KA-006 | The client shall calculate round trip latency from the current client timestamp minus echoed `client_sent_at_us`. |
| KA-007 | Pending keep alive requests shall time out after the configured timeout. |
| KA-008 | Timed-out keep alive requests shall be removed from the pending table. |
| KA-009 | Malformed keep alive responses shall be logged and dropped. |
| KA-010 | Unexpected, late, duplicate, or timestamp-mismatched keep alive responses shall be logged and dropped. |
| KA-011 | High keep alive latency shall be detected according to the configured threshold, window, count, and cooldown policy. |

## Alerts And Notifications

| Requirement ID | Requirement |
| --- | --- |
| ALT-001 | The client shall publish joystick alerts as structured notification events. |
| ALT-002 | Alert detection shall belong to client business logic. |
| ALT-003 | Notification delivery shall be behind a small publisher interface. |
| ALT-004 | The client shall publish `joystick.no_server` with severity `error` when no keep alive echo is received before timeout. |
| ALT-005 | The client shall clear `joystick.no_server` when a server echo is observed again. |
| ALT-006 | The client shall publish `joystick.disconnected` with severity `error` when joystick input is missing, closed, or unreadable. |
| ALT-007 | The client shall clear `joystick.disconnected` when joystick input reads successfully again. |
| ALT-008 | The client shall publish `joystick.high_latency` with severity `warning` when keep alive RTT exceeds the configured latency policy. |
| ALT-009 | The client shall clear `joystick.high_latency` when latency returns below threshold. |
| ALT-010 | Alert events shall include subject, severity, message, active state, client time, and structured details. |

## Calibration

| Requirement ID | Requirement |
| --- | --- |
| CAL-001 | Calibration shall prompt the user to move each required channel through minimum and maximum positions. |
| CAL-002 | Calibration shall detect the single changed axis or button for each channel. |
| CAL-003 | Calibration shall reject ambiguous or missing input changes and retry the current channel. |
| CAL-004 | Calibration shall write a client YAML file and a mapping YAML file. |
| CAL-005 | Calibration output file names shall allow only letters, numbers, dot, underscore, and hyphen. |
| CAL-006 | Calibration shall support a CLI device override with `-d` or `--device-path`, defaulting to `/dev/input/js0` when no YAML or CLI device is provided. |
| CAL-007 | After fixed channel calibration, calibration shall allow optional extra controls with displayed defaults `AUX3`, `AUX4`, and onward. |
| CAL-008 | Optional extra controls shall support learned joystick controls selected with `1` and constant values from `1000` to `2000` selected with `2`; entering `q` at the name prompt shall finish calibration. |
| CAL-007 | Calibration shall support an output directory option with `-o` or `--output-dir`, defaulting to the `output` subfolder of the current working directory. |

## Error Handling

| Requirement ID | Requirement |
| --- | --- |
| ERR-001 | Configuration file read or YAML parse errors shall be startup fatal. |
| ERR-002 | Configuration shape or validation errors shall be startup fatal. |
| ERR-003 | Invalid runtime options such as non-positive poll rate or timeout shall be startup fatal. |
| ERR-004 | Missing joystick devices, permission errors, device open errors, and joystick name read failures shall be reported clearly. |
| ERR-005 | Joystick device name mismatch shall be reported clearly with guidance to update expected name or device path. |
| ERR-006 | Joystick read errors during runtime shall cause reconnect behavior instead of process termination. |
| ERR-007 | UDP send errors shall be logged with throttling and shall not stop the runtime loop. |
| ERR-008 | Runtime misuse of unopened joystick readers or UDP senders shall be treated as programming errors. |
| ERR-009 | Channel mapping errors discovered at runtime shall be treated as configuration failures. |
| ERR-010 | Calibration write failures shall be fatal to calibration and require fixing output path permissions or disk state. |

## Architecture And Testability

| Requirement ID | Requirement |
| --- | --- |
| ARCH-001 | `main.py` shall be an entrypoint and application wiring layer only. |
| ARCH-002 | CLI parsing shall be isolated from runtime business logic. |
| ARCH-003 | YAML loading shall be isolated from runtime business logic. |
| ARCH-004 | Joystick hardware access shall be isolated behind a joystick input adapter or protocol. |
| ARCH-005 | UDP socket access shall be isolated behind a packet transport adapter or protocol. |
| ARCH-006 | Clock access shall be injectable or abstracted for deterministic timeout tests. |
| ARCH-007 | Mapping logic shall be testable with plain Python joystick state data. |
| ARCH-008 | Packet encoding and decoding shall be testable without running the client or server loop. |
| ARCH-009 | Keep alive scheduling, timeout, and latency behavior shall be testable with fake clocks and fake transports. |
| ARCH-010 | Notification publishing shall be testable with an in-memory publisher. |
| ARCH-011 | The implementation shall prefer composition and small protocols over inheritance hierarchies. |
