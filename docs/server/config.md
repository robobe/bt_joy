# Server Config File

The server config file is YAML. It defines the UDP listener, stream timeout
policy, adapter event stream, output adapters, and logging.

Create a starter config from the current effective defaults with
`dump_config` and shell redirection:

```bash
bt-joy-server dump_config > server.yaml
```

To create a new config from an existing one, dump the validated effective
configuration to a new file:

```bash
bt-joy-server dump_config -c /etc/bt-joy/server.yaml > ./server.yaml
```

This is useful after editing a config because `dump_config` loads the YAML,
applies supported command-line overrides, validates the result, and writes the
effective config to stdout. Redirect stdout to save that result as a config file.

Example with overrides:

```bash
bt-joy-server --log-level DEBUG dump_config -c /etc/bt-joy/server.yaml > ./debug-server.yaml
```

Use the generated file with `run`:

```bash
bt-joy-server run -c ./server.yaml
```

## Sections

| Section | Purpose |
| --- | --- |
| `server` | UDP bind address, bind port, and receive timeout. |
| `stream_monitor` | Joystick and keep alive timeout policy. |
| `adapter_event_stream` | Best-effort adapter events sent back to the latest client. |
| `adapters` | Named output adapters and adapter-specific configuration. |
| `log_level` | Server logging threshold. |

## Stream Monitor

`stream_monitor` controls when the server considers client input stale and
switches adapters to failsafe output.

```yaml
stream_monitor:
  joystick_timeout_s: 0.25
  keep_alive_timeout_s: 1.0
```

`joystick_timeout_s` is the maximum time the server waits after the last
joystick packet before treating joystick input as unavailable. Use a short value
so outputs stop quickly when control packets drop out.

`keep_alive_timeout_s` is the maximum time the server waits after the last keep
alive packet before treating the client connection as stale. Set it higher than
`joystick_timeout_s` so a brief control-packet gap can trigger failsafe before
the whole client is considered gone.

## Adapter Event Stream

`adapter_event_stream` controls best-effort status events sent from adapters
back to the most recent UDP client address.

```yaml
adapter_event_stream:
  enabled: true
  interval_s: 1.0
```

When `enabled` is `true`, the server periodically drains adapter events and
sends them to the latest client that has contacted the server. Events are
best-effort UDP responses; they may be dropped and are not replayed.

`interval_s` sets the minimum delay between event-stream sends. Use a lower
value for more responsive adapter feedback, or a higher value to reduce network
traffic and adapter-event polling.

## ZMQ Adapter

The built-in `zmq` adapter publishes joystick and failsafe state to ZMQ and
polls a ZMQ subscriber for external events. Payloads use MessagePack and are
sent as multipart messages:

```text
[topic_bytes, msgpack_payload_bytes]
```

Example:

```yaml
adapters:
  zmq:
    module: zmq
    config:
      publish:
        protocol: ipc
        endpoint: /tmp/bt_joy_server_pub.ipc
        bind: true
        topics:
          joystick_state: joystick.state
          failsafe: joystick.failsafe
      subscribe:
        protocol: ipc
        endpoint: /tmp/bt_joy_external_pub.ipc
        bind: false
        topics:
          - bt_joy.external
        max_messages_per_tick: 50
        max_queue_size: 1000
```

`write_channels` publishes `joystick.state` with `type`, `sequence`,
`timestamp_us`, and `channels`. Failsafe transitions publish `joystick.failsafe`
with `type`, `active`, and `reason`.

Inbound subscriber messages are read during `tick()` without blocking. Valid
messages are queued as `zmq_external` adapter events and returned by
`drain_events()`. Malformed messages are logged and dropped. If the queue is
full, the oldest queued event is dropped.
