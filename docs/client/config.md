# Client Config File

The client config file is YAML. It defines which Linux joystick device to read,
which mapping file converts raw joystick input into channel values, where UDP
packets are sent, how keep alive checks behave, and how client-side status is
reported.

Create a starter config from the packaged defaults with `dump_config`:

```bash
bt-joy dump_config > client.yaml
```

To normalize an existing config after editing it, dump the validated effective
configuration to a new file:

```bash
bt-joy dump_config -c /etc/bt-joy/client.yaml > ./client.yaml
```

`dump_config` loads YAML, applies supported command-line overrides, validates
the result, resolves relative mapping paths, and writes the effective config to
stdout. Use the generated file with `run`, `show`, or `calibration`:

```bash
bt-joy run -c ./client.yaml
bt-joy show -c ./client.yaml
bt-joy calibration -c ./client.yaml -o ./output
```

## Example

```yaml
device_path: /dev/input/js0
joystick_name: "STMicroelectronics BETAFPV Joystick"
mapping_path: default_mapping.yaml
poll_rate_hz: 50
server_host: 127.0.0.1
server_port: 9000
keep_alive_rate_hz: 1.0
keep_alive_timeout_sec: 1.0
high_latency_threshold_ms: 50.0
notification_publisher:
  - console
server_event_handler:
  module: server_events_stdout
  config: {}
log_level: INFO
```

## Fields

| Field | Required | Description |
| --- | --- | --- |
| `device_path` | No | Linux joystick device path. Defaults to `/dev/input/js0` when omitted or empty. |
| `joystick_name` | No | Expected joystick device name. When set, the client can reject a different device on the same path. Use `null` or omit it to accept any joystick name. |
| `mapping_path` | Yes | YAML mapping file that defines output channels. Relative paths are resolved from the directory that contains the client config file. |
| `poll_rate_hz` | Yes | Joystick polling rate and channel-frame send rate. Must be greater than zero. |
| `server_host` | Yes | UDP server host or IP address. |
| `server_port` | Yes | UDP server port. Must be an integer. |
| `keep_alive_rate_hz` | Yes | Rate for UDP keep alive requests sent to the server. Must be greater than zero. |
| `keep_alive_timeout_sec` | Yes | Time without a UDP keep alive response or MAVLink server heartbeat before the client reports the server as unavailable. Must be greater than zero. |
| `high_latency_threshold_ms` | No | Keep alive round-trip latency threshold used for high-latency alerts. Defaults to `100.0` and must be zero or greater. |
| `notification_publisher` | No | Runtime plugin or plugin list for client health notifications. The built-in value is `console`. Defaults to `console`. |
| `server_event_handler` | No | Runtime plugin for best-effort server events received over UDP. Accepts a mapping with `module` and `config`, or the legacy string alias `server_events_stdout`. |
| `log_level` | No | Logging threshold. Defaults to `INFO`. Valid values are `TRACE`, `DEBUG`, `INFO`, `SUCCESS`, `WARNING`, `ERROR`, and `CRITICAL`. |

## Mapping Path

`mapping_path` connects the client config to the joystick channel mapping file.
The mapping file describes each output channel and says whether it comes from an
axis, a button, or a constant value.

Absolute paths are used as written:

```yaml
mapping_path: /etc/bt-joy/betafpv_mapping.yaml
```

Relative paths are resolved next to the client config file:

```yaml
mapping_path: betafpv_mapping.yaml
```

For example, if the config is `/etc/bt-joy/client.yaml`, the relative mapping
path above resolves to `/etc/bt-joy/betafpv_mapping.yaml`.

## Timing

`poll_rate_hz` controls how often the joystick is read and how often channel
frames are sent. Higher values reduce input delay but increase CPU and network
traffic. The default config uses `50`, which sends a frame every 20 ms.

For the UDP backend, `keep_alive_rate_hz` controls how often the client asks the
server for a health response. For the MAVLink backend, outgoing heartbeat cadence
is configured under `backend.config.heartbeat_rate_hz`.

`keep_alive_timeout_sec` controls how long the client waits without server
communication before reporting the server as unavailable. UDP uses keep alive
responses. MAVLink uses incoming server `HEARTBEAT` messages from the configured
`server_heartbeat_source_system` and `server_heartbeat_source_component`.

`high_latency_threshold_ms` does not stop control output. It only marks keep
alive responses as high latency when their round-trip time is at or above the
configured threshold.

## Command-Line Overrides

The `run` command can override these YAML fields:

| Option | YAML field |
| --- | --- |
| `-d, --device-path PATH` | `device_path` |
| `-f, --poll-rate-hz HZ` | `poll_rate_hz` |
| `-k, --keep-alive-rate-hz HZ` | `keep_alive_rate_hz` |
| `-t, --keep-alive-timeout-sec SECONDS` | `keep_alive_timeout_sec` |

The global `--log-level LEVEL` option overrides `log_level` for config-backed
commands. `dump_config` is useful for checking the final values after applying
these overrides:

```bash
bt-joy --log-level DEBUG dump_config -c ./client.yaml
bt-joy run -c ./client.yaml -d /dev/input/js1 -f 100
```

## Validation

The client rejects invalid config before opening the joystick or sending UDP
packets. Required string fields must be present and non-empty. Numeric rates and
timeouts must be numbers greater than zero. `high_latency_threshold_ms` may be
zero, but it cannot be negative. Invalid `log_level` values are rejected.

## Notification Publisher Plugins

`notification_publisher` loads one or more runtime plugins for client health
notifications. The built-in alias is:

```yaml
notification_publisher: console
```

The same plugin can also be written in mapping form:

```yaml
notification_publisher:
  module: console
  config: {}
```

Use a list to publish each notification to multiple outputs:

```yaml
notification_publisher:
  - console
  - module: notify2
    config:
      app_name: bt-joy
      timeout_ms: 5000
      title: null
      icon_by_severity:
        error: dialog-error
        warning: dialog-warning
        info: dialog-information
```

Custom notification plugins must define `register()` with no required
arguments. `register()` returns the plugin class. The client constructs that
class with no arguments, validates the notification publisher methods, calls
`setup(config)`, and publishes each alert with `publish(event)`.

Built-in notification aliases are `console` and `notify2`. `notify2` sends
Linux desktop notifications and requires a desktop notification service.

## Server Event Plugin

`server_event_handler` loads a Python runtime plugin. The built-in alias is:

```yaml
server_event_handler:
  module: server_events_stdout
  config: {}
```

Custom plugins can be loaded from a standalone Python file:

```yaml
server_event_handler:
  module: /opt/bt-joy/plugins/my_server_event_plugin.py
  config:
    output_path: /tmp/server-events.log
```

The plugin module must define `register()` with no required arguments.
`register()` returns the plugin class. The client constructs that class with no
arguments, validates that it implements the plugin handler methods, and then
calls `setup(config)`.
