# joystick server side

the joystick application build as client server
the client read the joystick hardware map to channels data and send the data as udp package
the server receive the udp package unpack and notify the joystick state
The server may send asynchronous status packets to the latest known client UDP address.

## main functionality
- receive client joystick packet parse and publish it to consumer that implement as adapter (implement interface)
- receive client keep alive and echo it back
- if no joystick stream after receive joy and keep alive for declare timeout the server raise interrupt for consumer adapter
  - the interrupt has two level:
    - only joystick data missing
    - joystick and keep alive missing
- The server may send asynchronous status packets to the latest known client UDP address.
- The client does not need to request each status packet, but it must first send at least one packet so the server can learn its address.
- Status packets are best-effort UDP messages and must include a packet type,   timestamp, and sequence.

## server block diagram

```mermaid
flowchart LR
    client[Joystick client]
    udp[UDP socket listener]
    client_registry[Latest client address]
    parser[Packet parser]
    keepalive[Keep alive responder]
    monitor[Stream monitor]
    controller[Joystick controller]
    adapter[Output adapter]
    status[Status packet sender]
    consumer[Server consumer]

    client -->|joystick frame: channels, sequence, timestamp| udp
    client -->|keep alive request| udp
    udp -->|record source address| client_registry
    udp --> parser

    parser -->|valid joystick frame| controller
    parser -->|keep alive packet| keepalive
    keepalive -->|keep alive response| client

    controller -->|write channels| adapter
    monitor -->|joystick data missing| adapter
    monitor -->|joystick and keep alive missing| adapter
    adapter --> consumer

    adapter -->|drain_events| status
    monitor -->|server status / failsafe state| status
    client_registry -->|destination address| status
    status -->|async status packet: type, sequence, timestamp| client
```

## server interface

The server owns UDP receive, packet parsing, keep alive echo, stream timeout detection, and controller dispatch.
The consumer side is implemented only through an output adapter.

```python
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class AdapterEvent:
    name: str
    payload: dict[str, object]


class ServerOutputAdapter(Protocol):
    def __enter__(self) -> "ServerOutputAdapter":
        ...

    def __exit__(self, *_exc: object) -> None:
        ...

    def startup_check(self) -> None:
        ...

    def write_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        ...

    def enter_failsafe(self, reason: str) -> None:
        ...

    def exit_failsafe(self) -> None:
        ...

    def tick(self) -> None:
        ...

    def drain_events(self) -> list[AdapterEvent]:
        ...
```

### adapter callbacks

- `startup_check`: verify the consumer connection before the UDP loop starts.
- `write_channels`: receive parsed joystick channel data from valid joystick packets.
- `enter_failsafe`: receive server interrupts when joystick data is stale or both joystick data and keep alive are stale.
- `exit_failsafe`: receive notification when the stream is healthy again.
- `tick`: run adapter periodic work during UDP receive timeouts and after packets.
- `drain_events`: return adapter-originated events for the server to process. Return an empty list when the adapter has no data for the server.

The server calls `drain_events` after adapter callbacks such as `startup_check`, `write_channels`, `enter_failsafe`, `exit_failsafe`, and `tick`.
Adapter events are one-way messages from the adapter back to the server. The `name` field identifies the event type and `payload` contains event-specific data.

---

## server cli

The server is started with one required argument: the path to the server YAML config.

### client cli and config
The cli split to command and command argument

#### Commands
- version: show application version to stdout
- dump_config: dump config to stdout
- run: run joystick application that listen to incoming client udp packets parse it and notify adapters

#### command arguments

| command  | arguments  |
|---|---|
| version | no arguments |
| dump_config | -c: config path |
| run | check sub table |

| argument  | description  |
|---|---|
| -c | config path  |
| -a | listen address  |
| -p | listen port  |
| -t | joystick stream timeout |

```bash
bt-joy-server --config /etc/bt-joy/server.yaml
```


### server config

The YAML config must provide the UDP listener settings, stream timeout limits,
adapter event stream-back settings, and the output adapter settings used by the
server consumer.

```yaml
server:
  bind_host: "0.0.0.0"
  bind_port: 5005
  receive_timeout_s: 0.02

stream_monitor:
  joystick_timeout_s: 0.25
  keep_alive_timeout_s: 1.0

adapter_event_stream:
  enabled: true
  interval_s: 1.0

adapters:
  msp:
    module: my_user_adapters.msp_adapter
    config:
        serial_device: /dev/ttyAMA0
        baudrate: 115200
        rc_rate_hz: 50.0
        failsafe_channels: [1500, 1500, 1000, 1500, 1000, 1000, 1000, 1000]
        status_interval: 1.0
        status_timeout: 1.0
        rc_read_interval: 1.0
        rc_read_timeout: 0.05
        altitude_interval: 0.2
        altitude_timeout: 0.05

  mock:
    module: my_user_adapters.mock_adapter
    config:
        failsafe_channels: [1500, 1500, 1000, 1500, 1000, 1000, 1000, 1000]
```

---

## Server side Python module design

The server side should keep command parsing, YAML loading, UDP transport,
packet protocol handling, stream health, controller dispatch, adapter
integration, and status publication as separate boundaries. Runtime logic should
depend on small adapter protocols so packet handling and failsafe behavior can be
tested without opening sockets or connecting to a real consumer.

### Server module dependency diagram

```mermaid
flowchart TB
    Main["main.py<br/>entrypoint only"]
    Cli["cli.py<br/>parse command arguments"]
    ConfigLoader["config_loader.py<br/>load raw YAML"]
    ConfigBuilder["config_builder.py<br/>merge YAML + CLI overrides"]
    Models["models.py<br/>validated dataclass configs"]

    App["server_app.py<br/>command runners and receive loop"]
    AdapterProtocol["ports.py<br/>ServerOutputAdapter protocol"]
    TransportProtocol["ports.py<br/>PacketTransport protocol"]
    ClockProtocol["ports.py<br/>Clock protocol"]

    Udp["udp_server.py<br/>UDP socket listener"]
    Protocol["bt_joy.protocol<br/>decode client packets / encode responses"]
    KeepAlive["keep_alive.py<br/>echo response builder"]
    State["state.py<br/>latest client and stream timestamps"]
    Monitor["stream_monitor.py<br/>failsafe state machine"]
    Controller["controller.py<br/>validated channel dispatch"]
    Status["status.py<br/>async status packet publisher"]
    AdapterLoader["adapter_loader.py<br/>dynamic adapter import"]
    Adapters["adapters/*<br/>MSP / mock / user adapters"]

    Main --> Cli
    Main --> ConfigLoader
    Main --> ConfigBuilder
    Cli --> ConfigBuilder
    ConfigLoader --> ConfigBuilder
    ConfigBuilder --> Models
    Main --> App
    Models --> App

    App --> AdapterProtocol
    App --> TransportProtocol
    App --> ClockProtocol
    App --> Udp
    App --> Protocol
    App --> KeepAlive
    App --> State
    App --> Monitor
    App --> Controller
    App --> Status
    App --> AdapterLoader

    AdapterLoader --> Adapters
    Controller --> AdapterProtocol
    Monitor --> AdapterProtocol
    Status --> Protocol
    Status --> TransportProtocol
```

### Server runtime relation diagram

```mermaid
flowchart LR
    Run["command_run.py"] --> Load["load and validate ServerConfig"]
    Load --> Transport["UdpServer(bind_host, bind_port)"]
    Load --> Adapter["ServerOutputAdapter"]
    Load --> App["ServerApplication.run()"]

    App --> Receive["receive UDP datagram"]
    Receive --> Registry["record latest client address"]
    Receive --> Decode["decode packet"]

    Decode -->|joystick frame| StateJoy["update joystick timestamp"]
    StateJoy --> Controller["write_channels(channels, sequence, timestamp_us)"]
    Controller --> Adapter

    Decode -->|keep alive request| StateKeepAlive["update keep alive timestamp"]
    StateKeepAlive --> Echo["encode keep alive response"]
    Echo --> Transport

    App --> Monitor["check stream timeouts"]
    Monitor -->|joystick stale| AdapterFailsafe["enter_failsafe(joystick_timeout)"]
    Monitor -->|joystick and keep alive stale| AdapterFailsafeBoth["enter_failsafe(stream_timeout)"]
    Monitor -->|stream healthy again| AdapterExit["exit_failsafe()"]
    AdapterFailsafe --> Adapter
    AdapterFailsafeBoth --> Adapter
    AdapterExit --> Adapter

    App --> Tick["adapter.tick()"]
    Tick --> Events["adapter.drain_events()"]
    Events --> Status["status packet"]
    Registry --> Status
    Status --> Transport
```

### Embedding server runtime in another process

Use `ServerApplication` directly when the server runs inside another
application. The CLI `command_run.execute()` function owns command behavior and
blocks in `ServerApplication.run()`, so it is not the embedding API.

The host application should own the loop and call `process_once()`. Keep
`server.receive_timeout_s` small so `process_once()` returns frequently and the
host can perform its own work and shutdown checks.

```python
from contextlib import ExitStack
from pathlib import Path

from bt_joy.server.adapters.loader import CompositeServerAdapter, load_adapters
from bt_joy.server.config.builder import ServerConfigBuilder
from bt_joy.server.config.loader import YamlConfigLoader
from bt_joy.server.config.models import CliOptions, CommandName
from bt_joy.server.runtime.app import ServerApplication
from bt_joy.server.runtime.clock import SystemClock
from bt_joy.server.runtime.transport import UdpPacketTransport


raw = YamlConfigLoader().load(Path("server.yaml"))
config = ServerConfigBuilder().build(raw, CliOptions(command=CommandName.RUN))
adapters = load_adapters(config)

with ExitStack() as stack:
    opened_adapters = [stack.enter_context(adapter) for adapter in adapters]
    adapter = CompositeServerAdapter(opened_adapters)
    adapter.startup_check()

    transport = UdpPacketTransport(
        config.server.bind_host,
        config.server.bind_port,
        config.server.receive_timeout_s,
    )
    app = ServerApplication(config, transport, adapter, SystemClock())

    try:
        while host_application_is_running():
            app.process_once()
            run_other_host_work()
    finally:
        transport.close()
```

A complete helper example is available in
`bt_joy/bt_joy/server/example/embedded_server.py`.

### Server module boundary rules

- `cli.py` is the only server module that parses command-line arguments.
- `main.py` owns application wiring: parse, load config, build config,
  configure logging, create adapters, and dispatch commands.
- YAML loading and config validation stay outside the UDP receive loop.
- Packet encoding and decoding stay in `bt_joy.protocol` so client and server
  use the same packet names and binary layout.
- Runtime business logic is concentrated in `server_app.py` and depends on
  protocol-style adapters from `ports.py`.
- UDP side effects stay behind `udp_server.py`.
- Consumer side effects stay behind `ServerOutputAdapter`; the server never
  imports adapter-specific transport details except through the adapter loader.
- Failsafe decisions belong to `stream_monitor.py`; adapters only execute the
  requested failsafe transition.


## Flows

### Server joystick packet processing

```mermaid
sequenceDiagram
    participant Transport as UdpServer
    participant App as ServerApplication
    participant Protocol as bt_joy.protocol
    participant State as Stream state
    participant Controller as Joystick controller
    participant Adapter as ServerOutputAdapter

    Transport->>App: datagram, client_address
    App->>App: record latest client address
    App->>Protocol: decode packet
    Protocol-->>App: joystick frame(channels, sequence, timestamp_us)
    App->>State: update joystick timestamp
    App->>Controller: write_channels(channels, sequence, timestamp_us)
    Controller->>Adapter: write_channels(channels, sequence, timestamp_us)
```


### Server failsafe flow

```mermaid
sequenceDiagram
    participant App as ServerApplication
    participant Clock as Clock
    participant State as Stream state
    participant Monitor as Stream monitor
    participant Adapter as ServerOutputAdapter
    participant Status as Status publisher

    App->>Clock: now()
    Clock-->>App: now_s
    App->>State: read last joystick and keep alive timestamps
    App->>Monitor: evaluate(now_s, stream timestamps)

    alt joystick data stale and keep alive healthy
        Monitor-->>App: joystick_timeout
        App->>State: set failsafe_reason = joystick_timeout
        App->>Adapter: enter_failsafe("joystick_timeout")
    else joystick data stale and keep alive stale
        Monitor-->>App: stream_timeout
        App->>State: set failsafe_reason = stream_timeout
        App->>Adapter: enter_failsafe("stream_timeout")
    else stream healthy after failsafe
        Monitor-->>App: healthy
        App->>State: clear failsafe_reason
        App->>Adapter: exit_failsafe()
    else no failsafe transition
        Monitor-->>App: unchanged
    end

    App->>Adapter: drain_events()
    Adapter-->>App: adapter events
    App->>Status: publish server status when a client address is known
```

---

### Adapter event stream back to client

Adapter event stream-back is controlled by `adapter_event_stream.enabled`.
When enabled, the server drains adapter events at most once per
`adapter_event_stream.interval_s` seconds and sends each event as a best-effort
UDP adapter event packet encoded by `bt_joy.protocol`.

The default is enabled with `interval_s: 1.0`. Setting `interval_s: 0` drains on
every receive-loop iteration. Setting `enabled: false` disables stream-back and
the server does not call `drain_events()` for this feature.

```mermaid
sequenceDiagram
    participant Adapter as ServerOutputAdapter
    participant App as ServerApplication
    participant Registry as Latest client address
    participant Protocol as bt_joy.protocol
    participant Transport as UdpServer
    participant Client as Joystick client

    App->>Adapter: drain_events()
    Adapter-->>App: list[AdapterEvent]

    alt no adapter events
        App->>App: continue receive loop
    else adapter events and no known client address
        App->>App: drop drained events because destination is unknown
    else adapter events and latest client address known
        App->>Registry: read latest client address
        Registry-->>App: client_address

        loop for each adapter event
            App->>Protocol: encode adapter event packet(event.name, event.payload, sequence, timestamp_us)
            Protocol-->>App: adapter event datagram
            App->>Transport: send_to(adapter event datagram, client_address)
            Transport-->>Client: async adapter event packet
        end
    end
```

Events are sent only after the server has learned a latest client address from a
joystick or keepalive packet. If no client packet has been received yet, the
server has no return address and drops due adapter events instead of blocking the
receive loop or retaining stale adapter status.
