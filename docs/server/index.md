# Server Command

`bt-joy-server` runs the joystick UDP server. It listens for client joystick
channel packets and keep alive packets, tracks stream health, and forwards valid
channel frames to the configured server adapters.

## Commands

```bash
bt-joy-server [--log-level LEVEL] COMMAND [OPTIONS]
```

| Command | Description |
| --- | --- |
| `version` | Print the installed server package version. |
| `dump_config` | Load the server YAML, apply supported CLI overrides, validate it, and print the effective YAML to stdout. If `-c` is omitted, built-in defaults are printed. |
| `run` | Start the UDP server and block until the process is stopped. |

`--log-level` can be `TRACE`, `DEBUG`, `INFO`, `SUCCESS`, `WARNING`, `ERROR`, or
`CRITICAL`. When provided, it overrides the YAML `log_level` value.

## Common Usage

Print the version:

```bash
bt-joy-server version
```

Inspect the built-in default config:

```bash
bt-joy-server dump_config
```

Inspect a config file after validation and CLI overrides:

```bash
bt-joy-server dump_config -c /etc/bt-joy/server.yaml
```

Run with a config file:

```bash
bt-joy-server run -c /etc/bt-joy/server.yaml
```

Run with listener and joystick timeout overrides:

```bash
bt-joy-server run -c /etc/bt-joy/server.yaml -a 0.0.0.0 -p 9000 -t 0.25
```

## `run` Options

| Option | YAML field overridden | Description |
| --- | --- | --- |
| `-c, --config PATH` | none | Server YAML file. Built-in defaults are used when omitted. |
| `-a, --bind-host HOST` | `server.bind_host` | UDP address to bind. |
| `-p, --bind-port PORT` | `server.bind_port` | UDP port to bind. |
| `-t, --joystick-timeout-s SECONDS` | `stream_monitor.joystick_timeout_s` | Time without joystick channel frames before entering failsafe. |

## Config File

The server YAML controls the UDP listener, stream timeout policy, adapter event
stream-back, output adapters, and logging.

```yaml
server:
  bind_host: 0.0.0.0
  bind_port: 9000
  receive_timeout_s: 0.02

stream_monitor:
  joystick_timeout_s: 0.25
  keep_alive_timeout_s: 1.0

adapter_event_stream:
  enabled: true
  interval_s: 1.0

adapters:
  mock:
    module: bt_joy.server.adapters.mock
    config:
      failsafe_channels:
      - 1500
      - 1500
      - 1000
      - 1500
      - 1000
      - 1000
      - 1000
      - 1000

log_level: INFO
```

The `server` section configures the UDP socket. `stream_monitor` defines when
the server enters failsafe after missing joystick or keep alive traffic.
`adapter_event_stream` controls best-effort adapter events sent back to the most
recent client address. `adapters` is a mapping of adapter names to Python modules
and adapter-specific configuration.

See [adapter.md](adapter.md) for adapter module requirements and examples.
See [feedback.md](feedback.md) for the adapter feedback path, ZMQ message
format, and client event format.
