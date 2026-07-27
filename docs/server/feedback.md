# Server Feedback Path

The server can send adapter feedback back to the joystick client as best-effort
UDP adapter events. This path is intended for status, diagnostics, acknowledgments,
or adapter-specific data that should be visible to the client while the normal
joystick channel stream continues from client to server.

## End-to-end flow

```mermaid
flowchart LR
    External["External process"]
    ZmqIn["ZMQ PUB<br/>bt_joy.external"]
    Adapter["Server ZMQ adapter"]
    Queue["AdapterEvent queue"]
    Server["bt-joy-server"]
    Client["bt-joy client"]
    Handler["client server_event_handler"]

    External --> ZmqIn --> Adapter --> Queue --> Server --> Client --> Handler
```

The flow has three steps:

1. An adapter creates an `AdapterEvent`, either directly in custom adapter code
   or indirectly through the built-in ZMQ adapter subscriber.
2. `bt-joy-server` periodically calls `drain_events()` when
   `adapter_event_stream.enabled` is true.
3. The server packs each event as a UDP adapter-event packet and sends it to the
   most recent client address learned from a joystick or keep-alive packet.

Feedback is best effort. Events are not acknowledged, retried, or replayed. If
the server has not received any client packet yet, there is no client address and
events are dropped.

## Server configuration

Enable the adapter event stream and configure the ZMQ adapter:

```yaml
adapter_event_stream:
  enabled: true
  interval_s: 0.1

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

Install the optional ZMQ dependencies before using the built-in `zmq` adapter:

```bash
pip install -e "bt_joy[zmq]"
```

`interval_s` is the minimum delay between server attempts to drain adapter
events. Lower values make feedback more responsive; higher values reduce UDP
traffic and adapter polling work.

## ZMQ adapter behavior

The built-in ZMQ adapter has two independent sockets:

| Direction | Socket | Default endpoint | Default topics | Purpose |
| --- | --- | --- | --- | --- |
| Server to external process | PUB | `ipc:///tmp/bt_joy_server_pub.ipc` | `joystick.state`, `joystick.failsafe` | Publish server telemetry. |
| External process to server | SUB | `ipc:///tmp/bt_joy_external_pub.ipc` | `bt_joy.external` | Receive external feedback events for the client. |

ZMQ messages use multipart framing:

```text
[topic_bytes, msgpack_payload_bytes]
```

`topic_bytes` is UTF-8. `msgpack_payload_bytes` is a MessagePack-encoded value.
For feedback to the client, publish to one of the configured `subscribe.topics`.
The current default is `bt_joy.external`.

The adapter converts each valid inbound ZMQ message to:

```python
AdapterEvent(
    name="zmq_external",
    payload={
        "topic": "<received topic>",
        "payload": <decoded MessagePack payload>,
    },
)
```

Malformed ZMQ messages are logged and dropped. If the queue is full, the oldest
queued event is dropped.

## Publish feedback into the ZMQ adapter

Example external publisher:

```python
#!/usr/bin/env python3

import time

import msgpack
import zmq

context = zmq.Context()
socket = context.socket(zmq.PUB)
socket.bind("ipc:///tmp/bt_joy_external_pub.ipc")

# Give subscribers a moment to connect before the first message.
time.sleep(0.2)

payload = {
    "type": "adapter_status",
    "level": "info",
    "message": "motor controller ready",
    "timestamp_us": time.time_ns() // 1000,
}

socket.send_multipart(
    [
        b"bt_joy.external",
        msgpack.packb(payload, use_bin_type=True),
    ]
)

socket.close()
context.term()
```

The same behavior is available in the repository mock:

```bash
python3 bt_joy/examples/zmq_mock.py
```

The mock subscribes to server telemetry and publishes periodic
`bt_joy.external` feedback messages.

## UDP adapter-event packet format

When `bt-joy-server` drains an `AdapterEvent`, it packs the event with
`bt_joy.protocol.pack_adapter_event()`.

Binary frame layout:

| Field | Type | Description |
| --- | --- | --- |
| `magic` | 4 bytes | ASCII `BTSE`. |
| `version` | `uint8` | Protocol version, currently `1`. |
| `sequence` | `uint32` little-endian | Server-side adapter-event sequence. |
| `timestamp_us` | `uint64` little-endian | Server send timestamp in microseconds. |
| `name_size` | `uint8` | UTF-8 byte length of the event name. |
| `payload_size` | `uint16` little-endian | UTF-8 byte length of the JSON payload. |
| `name` | bytes | Event name, for ZMQ feedback usually `zmq_external`. |
| `payload` | bytes | JSON object encoded as compact UTF-8 JSON. |
| `crc32` | `uint32` little-endian | CRC32 over all previous frame bytes. |

Limits:

| Item | Limit |
| --- | --- |
| Event name | 255 UTF-8 bytes. |
| JSON payload | 65535 UTF-8 bytes. |
| Payload root | Must be a JSON object. |

For a ZMQ feedback message, the client receives an event like:

```text
name = "zmq_external"
payload = {
  "topic": "bt_joy.external",
  "payload": {
    "type": "adapter_status",
    "level": "info",
    "message": "motor controller ready",
    "timestamp_us": 1710000000000000
  }
}
```

## Client handling

The client must be running so the server can learn its UDP address. Configure a
client-side `server_event_handler` to consume feedback events:

```yaml
server_event_handler:
  module: server_events_stdout
  config: {}
```

The built-in `server_events_stdout` handler prints decoded adapter events. A
custom client handler receives:

```python
handle_event(
    sequence: int,
    timestamp_us: int,
    name: str,
    payload: dict[str, object],
) -> None
```

Use `name == "zmq_external"` to identify feedback that came through the ZMQ
adapter, then inspect `payload["topic"]` and `payload["payload"]` for the
application-specific message.

## Custom adapter feedback

A custom server adapter can skip ZMQ and return events directly from
`drain_events()`:

```python
from bt_joy.server.runtime.ports import AdapterEvent


class MyAdapter:
    def __init__(self) -> None:
        self._events: list[AdapterEvent] = []

    def tick(self) -> None:
        self._events.append(
            AdapterEvent(
                name="adapter_status",
                payload={"ready": True, "message": "adapter ready"},
            )
        )

    def drain_events(self) -> list[AdapterEvent]:
        events = list(self._events)
        self._events.clear()
        return events
```

Payload values must be JSON-serializable because the server sends them to the
client as JSON inside the UDP adapter-event packet.
