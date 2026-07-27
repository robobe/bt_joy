# Client Command

`bt-joy` runs the joystick UDP client. It reads a Linux joystick device, maps
raw axes and buttons to channel values, sends channel frames to the configured
server, and exchanges keep alive packets so connection health can be monitored.

## Commands

```bash
bt-joy [--log-level LEVEL] COMMAND [OPTIONS]
```

| Command | Description |
| --- | --- |
| `version` | Print the installed client package version. |
| `dump_config` | Load the client YAML, apply supported CLI overrides, validate it, and print the effective YAML to stdout. If `-c` is omitted, the packaged default config is printed. |
| `run` | Start the joystick client and block until the process is stopped. |
| `show` | Display raw joystick input beside mapped channel output without sending UDP control frames. |
| `jtest` | Display raw joystick axes and buttons when values change, without config or mapping files. |
| `calibration` | Learn joystick axes and buttons, then write generated client and mapping YAML files. |

`--log-level` can be `TRACE`, `DEBUG`, `INFO`, `SUCCESS`, `WARNING`, `ERROR`, or
`CRITICAL`. When provided, it overrides the YAML `log_level` value.

## Common Usage

Print the version:

```bash
bt-joy version
```

Inspect the packaged default config:

```bash
bt-joy dump_config
```

Inspect a config file after validation:

```bash
bt-joy dump_config -c /etc/bt-joy/client.yaml
```

Run with a config file:

```bash
bt-joy run -c /etc/bt-joy/client.yaml
```

Run with joystick and timing overrides:

```bash
bt-joy run -c /etc/bt-joy/client.yaml -d /dev/input/js0 -f 50 -k 1.0 -t 1.0
```

Show local joystick and channel values:

```bash
bt-joy show -c /etc/bt-joy/client.yaml
```

Inspect raw joystick input without a config file:

```bash
bt-joy jtest -d /dev/input/js0
```

Generate calibration files:

```bash
bt-joy calibration -d /dev/input/js0 -o ./output
```

Calibration learns `roll`, `pitch`, `throttle`, `yaw`, `arm`, and `aux2` first.
After `aux2`, it offers optional extra controls. Press Enter at the name prompt
to accept the displayed default such as `AUX3`, which is written as `aux3`, or
type `q` to finish. Extra controls can be learned joystick controls or constant
values from `1000` to `2000`; choose `1` for a learned control or `2` for a
constant.

## `run` Options

| Option | YAML field overridden | Description |
| --- | --- | --- |
| `-c, --config PATH` | none | Client YAML file. The packaged default is used when omitted. |
| `-d, --device-path PATH` | `device_path` | Linux joystick device to read. |
| `-f, --poll-rate-hz HZ` | `poll_rate_hz` | Joystick polling and channel frame send rate. |
| `-k, --keep-alive-rate-hz HZ` | `keep_alive_rate_hz` | UDP keep alive request rate. |
| `-t, --keep-alive-timeout-sec SECONDS` | `keep_alive_timeout_sec` | Time without UDP keep alive response or MAVLink server heartbeat before reporting the server unavailable. |

## `jtest` Options

| Option | Description |
| --- | --- |
| `-d, --device-path PATH` | Linux joystick device to read. Defaults to `/dev/input/js0`. |

`jtest` polls at 50 Hz and prints the first raw axes/buttons snapshot, then only
prints again when an axis or button value changes.

## Config File

The client YAML controls joystick input, mapping, backend output, keep alive
health checks, alert publishing, server event handling, and logging.

```yaml
device_path: /dev/input/js0
mapping_path: default_mapping.yaml
poll_rate_hz: 50
server_host: 127.0.0.1
server_port: 9000
keep_alive_rate_hz: 1.0
keep_alive_timeout_sec: 1.0
high_latency_threshold_ms: 100.0
notification_publisher:
  - console
server_event_handler:
  module: server_events_stdout
  config: {}
log_level: INFO
```

`mapping_path` may be absolute or relative to the client YAML file. The mapping
file defines the channel list produced from joystick axes, buttons, and constant
values.
