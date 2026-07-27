# Server Event Plugin

Server events let a server output adapter send status or telemetry back to the
joystick client. The normal joystick channel stream still flows from client to
server. Server events are the reverse path: an adapter records adapter-specific
events, the server drains them, encodes them as UDP adapter event packets, and
the client dispatches each decoded event to the configured
`server_event_handler` plugin.

This path is best effort. Events are sent over UDP to the latest client address
known by the server, so they can be dropped by the network or ignored when no
client has contacted the server yet. They are intended for status, diagnostics,
or UI updates, not for safety-critical control.

## Flow

```mermaid
sequenceDiagram
    participant Adapter as Server output adapter
    participant Server as ServerApplication
    participant Protocol as bt_joy.protocol
    participant UDP as UDP transport
    participant Client as ClientApplication
    participant Handler as server_event_handler plugin

    Adapter-->>Server: AdapterEvent(name, payload)
    Server->>Adapter: drain_events()
    Adapter-->>Server: list[AdapterEvent]

    loop for each adapter event
        Server->>Protocol: pack_adapter_event(name, payload, sequence, timestamp_us)
        Protocol-->>Server: UDP datagram
        Server->>UDP: send_to(datagram, latest_client_address)
        UDP-->>Client: adapter event packet
        Client->>Protocol: is_adapter_event(packet)
        Client->>Protocol: unpack_adapter_event(packet)
        Protocol-->>Client: sequence, timestamp_us, name, payload
        Client->>Handler: handle_event(sequence, timestamp_us, name, payload)
    end
```

The client receives server event packets through the same nonblocking UDP socket
used for keep-alive responses. Keep-alive packets are handled by keep-alive
logic first. Adapter event packets are detected with
`bt_joy.protocol.is_adapter_event`, decoded with
`bt_joy.protocol.unpack_adapter_event`, and then delivered to the plugin.
Malformed event packets are logged and dropped without stopping the client loop.

## Message Contents

The server sends an adapter event packet with this decoded shape:

| field | type | description |
| --- | --- | --- |
| `sequence` | `int` | Server-side event sequence number. It increments for each sent adapter event. |
| `timestamp_us` | `int` | Server timestamp in microseconds when the event packet was created. |
| `name` | `str` | Stable event name supplied by the server adapter, such as `mock_status`. |
| `payload` | `dict[str, Any]` | JSON object supplied by the server adapter. Payload values must be JSON serializable. |

On the wire, the packet uses the `BTSE` adapter-event magic, protocol version,
sequence, timestamp, UTF-8 event name, JSON payload object, and a CRC32 trailer.
The plugin does not parse this binary format directly; it receives the decoded
Python values from the client.

## Plugin Handling

`server_event_handler` selects the runtime plugin:

```yaml
server_event_handler:
  module: server_events_stdout
  config: {}
```

The built-in `server_events_stdout` handler prints each decoded event as:

```text
server_event seq=<sequence> timestamp_us=<timestamp_us> name=<name> payload=<payload_json>
```

Custom plugins can be loaded from a `.py` file. The module must define a
no-argument `register()` function that returns a class implementing the client
plugin handler protocol:

```python
from typing import Any


class PluginHandler:
    def __enter__(self) -> "PluginHandler":
        return self

    def __exit__(self, *_exc: object) -> None:
        pass

    def name(self) -> str:
        return "my_server_event_handler"

    def version(self) -> str:
        return "0.1.0"

    def setup(self, config: dict[str, Any]) -> None:
        self.config = config

    def handle_event(
        self,
        sequence: int,
        timestamp_us: int,
        name: str,
        payload: dict[str, Any],
    ) -> None:
        if name == "mock_status":
            print(sequence, timestamp_us, payload)


def register() -> type[PluginHandler]:
    return PluginHandler
```

`setup(config)` receives the `server_event_handler.config` mapping from the
client YAML. `handle_event(...)` is called once for each decoded server event.
Handlers should return quickly so they do not delay joystick polling,
keep-alive handling, or later server events.
