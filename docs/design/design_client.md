# joystick client side

the joystick application build as client server
the client read the joystick hardware map to channels data and send the data as udp package
the server receive the udp package unpack and notify the joystick state

## Additional functionality
- The client operation can config from yaml configuration file and argument that override the yaml config from cli
- The client keep keep alive like ping the ping contain client time stamp that the server echo back. more about keep alive and separate subject
- the server listen to client data and fall to failsafe if it start to get data from client and stop for configure interval of time, it can handle failesafe logic or raise interrupt for other subprocess or logic to handle

## client 

### client cli and config
The cli split to command and command argument

#### Commands
- calibration: run calibration routine that learn the joystick axis and buttons and create yaml mapping file
- version: show application version to stdout
- dump_config: dump config to stdout
- show: show joystick input and channel output
- jtest: show raw joystick axes and buttons without config or mapping
- run: run joystick application that read config override with cli argument read joystick input map and send udp packet to server

#### command arguments

| command  | arguments  |
|---|---|
| calibration  | `-c`: config path, `-d`: input device path, `-o`: output folder |
| version | no arguments |
| dump_config | -c: config path |
| show  | -c config path |
| jtest | `-d`: input device path, defaults to `/dev/input/js0` |
| run | check sub table |

#### run command arguments

| argument  | description  |
|---|---|
| -c | config path  |
| -d | input device path |
| -f | joystick read pull rate |
| -k | keep alive rate |
| -t | keep alive timeout |

#### calibration command arguments

| argument  | description  |
|---|---|
| -c | config path |
| -d | input device path, defaults to `/dev/input/js0` when not configured |
| -o | output folder for generated client and mapping YAML files, defaults to `./output` |

Calibration learns the fixed channels `roll`, `pitch`, `throttle`, `yaw`,
`arm`, and `aux2` first. After `aux2`, it prompts for optional extra controls.
The extra-control name prompt displays defaults like `AUX3`; pressing Enter
writes the lowercase mapping name such as `aux3`, and entering `q` finishes.
Extra controls can be learned joystick controls or constant values from
`1000` to `2000`; choose `1` for a learned control or `2` for a constant.

## Application block diagram

```mermaid
flowchart LR
    subgraph Client["Joystick client"]
        CLI["CLI command<br/>run / show / calibration"]
        Config["YAML config<br/>+ CLI overrides"]
        Device["Joystick hardware<br/>input device"]
        Reader["Input reader<br/>poll joystick"]
        Mapper["Mapping logic<br/>axis/buttons -> channels"]
        Packet["UDP packet builder<br/>channels + keep alive"]
        AlertMonitor["Alert monitor<br/>server / joystick / latency"]
        Notifier["Notify publisher<br/>joystick alerts"]
        EventHandler["Server event handler<br/>configured adapter"]
    end

    subgraph Network["UDP network"]
        Data["Joystick data packet"]
        Ping["Keep alive ping<br/>client timestamp"]
        Echo["Keep alive echo"]
        ServerEvents["Server event stream<br/>adapter events"]
    end

    subgraph Server["Joystick server"]
        Receiver["UDP receiver"]
        Unpack["Packet unpacker"]
        State["Joystick state notifier"]
        Watchdog["Keep alive / data watchdog"]
        Failsafe["Failsafe handler<br/>or interrupt"]
        AdapterEvents["Adapter event publisher"]
    end

    CLI --> Config
    Config --> Reader
    Device --> Reader
    Reader --> Mapper
    Mapper --> Packet
    Reader --> AlertMonitor
    Packet --> AlertMonitor
    AlertMonitor --> Notifier

    Packet --> Data --> Receiver
    Packet --> Ping --> Receiver
    Receiver --> Echo --> Packet
    Echo --> AlertMonitor
    AdapterEvents --> ServerEvents --> Packet
    Packet --> EventHandler

    Receiver --> Unpack
    Unpack --> State
    Receiver --> Watchdog
    Watchdog -->|"timeout after data started"| Failsafe
```

## Client side Python module design

The client side should keep application wiring separate from hardware, file,
CLI, protocol, and socket boundaries. Business logic depends on small protocols
so it can be tested with fake joystick input, fake clocks, and fake transports.

### Client module dependency diagram

```mermaid
flowchart TB
    Main["main.py<br/>entrypoint only"]
    Cli["cli.py<br/>parse command arguments"]
    ConfigLoader["config_loader.py<br/>load raw YAML"]
    ConfigBuilder["config_builder.py<br/>merge YAML + CLI overrides"]
    Models["models.py<br/>validated dataclass configs"]

    App["client_app.py<br/>command runners and client loop"]
    InputProtocol["ports.py<br/>JoystickInput protocol"]
    TransportProtocol["ports.py<br/>PacketTransport protocol"]
    ClockProtocol["ports.py<br/>Clock protocol"]
    HandlerProtocol["ports.py<br/>PluginHandler protocol"]

    LinuxInput["joystick_input.py<br/>hardware adapter"]
    Mapper["mapping.py<br/>axis/buttons to channels"]
    Protocol["protocol.py<br/>encode/decode packets"]
    Udp["udp_transport.py<br/>UDP socket adapter"]
    KeepAlive["keep_alive.py<br/>ping scheduling and timeout state"]
    Alerts["alerts.py<br/>alert model and monitor"]
    Notify["notify.py<br/>notification publisher"]
    HandlerLoader["server_event_handler_loader.py<br/>load local handler"]
    StdoutHandler["plugins/server_events_stdout.py<br/>default event plugin"]
    Calibration["calibration.py<br/>learn joystick mapping"]
    Show["show.py<br/>display input and channel output"]

    Main --> Cli
    Main --> ConfigLoader
    Main --> ConfigBuilder
    Cli --> ConfigBuilder
    ConfigLoader --> ConfigBuilder
    ConfigBuilder --> Models
    Main --> App
    Models --> App
    Models --> HandlerLoader
    HandlerLoader --> StdoutHandler
    HandlerProtocol --> App

    App --> InputProtocol
    App --> TransportProtocol
    App --> ClockProtocol
    App --> Mapper
    App --> Protocol
    App --> KeepAlive
    App --> Alerts
    App --> Notify
    App --> Calibration
    App --> Show

    LinuxInput -.implements.-> InputProtocol
    Udp -.implements.-> TransportProtocol
```

## Notify model and subject

The client should publish joystick alerts as structured notification events.
Alert detection belongs in client business logic, while notification delivery is
behind a small publisher interface so tests can use an in-memory fake.

### Notification subjects

| subject | trigger | severity | clear condition |
|---|---|---|---|
| `joystick.no_server` | no keep alive echo is received before the configured timeout | error | server echo is observed again |
| `joystick.disconnected` | joystick input adapter reports device missing, closed, or unreadable | error | joystick input reads successfully again |
| `joystick.high_latency` | keep alive round trip time is greater than configured latency threshold | warning | latency returns below threshold |

### Alert model

```python
from dataclasses import dataclass
from enum import Enum


class AlertSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class JoystickAlert:
    subject: str
    severity: AlertSeverity
    message: str
    active: bool
    client_time_sec: float
    details: dict[str, str | int | float | bool]
```

### Notify module diagram

```mermaid
flowchart LR
    App["ClientApplication"]
    Input["JoystickInput"]
    KeepAlive["KeepAliveScheduler"]
    Latency["LatencyMonitor"]
    AlertMonitor["JoystickAlertMonitor"]
    Publisher["NotificationPublisher protocol"]
    Console["ConsoleNotificationPublisher"]
    Memory["InMemoryNotificationPublisher<br/>tests"]

    App --> Input
    App --> KeepAlive
    App --> Latency
    Input -->|"read error / reconnect"| AlertMonitor
    KeepAlive -->|"echo timeout / echo restored"| AlertMonitor
    Latency -->|"RTT above threshold / recovered"| AlertMonitor
    AlertMonitor -->|"JoystickAlert"| Publisher

    Console -.implements.-> Publisher
    Memory -.implements.-> Publisher
```

### Notify runtime flow

```mermaid
sequenceDiagram
    participant App as ClientApplication
    participant Input as JoystickInput
    participant KeepAlive as KeepAliveScheduler
    participant Alerts as JoystickAlertMonitor
    participant Notify as NotificationPublisher

    App->>Input: read_state()
    alt joystick read fails
        Input-->>App: device error
        App->>Alerts: joystick_disconnected(error, now)
        Alerts->>Notify: publish(joystick.disconnected active=true)
    else joystick read succeeds after failure
        Input-->>App: JoystickState
        App->>Alerts: joystick_connected(now)
        Alerts->>Notify: publish(joystick.disconnected active=false)
    end

    App->>KeepAlive: check_timeout(now)
    alt no server echo before timeout
        KeepAlive-->>App: timed out
        App->>Alerts: no_server(now)
        Alerts->>Notify: publish(joystick.no_server active=true)
    else echo received with high RTT
        KeepAlive-->>App: latency_ms
        App->>Alerts: latency_sample(latency_ms, now)
        Alerts->>Notify: publish(joystick.high_latency active=true)
    else echo received and healthy
        KeepAlive-->>App: healthy
        App->>Alerts: server_healthy(now)
        Alerts->>Notify: publish(clear alerts)
    end
```

### Client application build flow

```mermaid
flowchart LR
    Start["main()"]
    Parse["CliParser.parse()<br/>CliOptions"]
    Load["YamlConfigLoader.load(path)<br/>RawYamlConfig"]
    Build["ClientConfigBuilder.build()<br/>ClientConfig"]
    Ports["Create adapters<br/>JoystickInput / UdpTransport / Clock"]
    Services["Create services<br/>Mapper / PacketCodec / KeepAlive / AlertMonitor"]
    Notify["Create notification publisher"]
    Runner["Create ClientApplication"]
    Command{"command"}

    Start --> Parse
    Parse --> Load
    Parse --> Build
    Load --> Build
    Build --> Ports
    Build --> Services
    Build --> Notify
    Ports --> Runner
    Services --> Runner
    Notify --> Runner
    Runner --> Command

    Command -->|"run"| Run["run loop"]
    Command -->|"show"| ShowCmd["show input and mapped channels"]
    Command -->|"calibration"| CalibCmd["write mapping YAML"]
    Command -->|"dump_config"| Dump["print validated config"]
    Command -->|"version"| Version["print version"]
```

### Client runtime loop

```mermaid
sequenceDiagram
    participant App as ClientApplication
    participant Input as JoystickInput
    participant Mapper as ChannelMapper
    participant Codec as PacketCodec
    participant KeepAlive as KeepAliveScheduler
    participant Alerts as JoystickAlertMonitor
    participant Notify as NotificationPublisher
    participant Transport as PacketTransport
    participant Server as UDP server

    loop poll_rate_hz
        App->>Input: read_state()
        Input-->>App: JoystickState
        App->>Alerts: observe_joystick_ok(now)
        App->>Mapper: map(state)
        Mapper-->>App: ChannelState
        App->>Codec: encode_channels(channels)
        Codec-->>App: bytes
        App->>Transport: send(packet)
        Transport->>Server: UDP channel packet
    end

    loop keep_alive_rate_hz
        App->>KeepAlive: next_ping(now)
        KeepAlive-->>App: client timestamp
        App->>Codec: encode_ping(timestamp)
        Codec-->>App: bytes
        App->>Transport: send(packet)
        Transport->>Server: UDP ping
        Server-->>Transport: UDP echo
        Transport-->>App: echo packet
        App->>Codec: decode_echo(packet)
        Codec-->>App: echoed timestamp
        App->>KeepAlive: observe_echo(timestamp, now)
        KeepAlive-->>App: round trip latency
        App->>Alerts: observe_server_latency(latency, now)
        Alerts-->>Notify: publish alert or recovery
    end
```

### Server event stream runtime flow

The client receives server event stream packets through the same nonblocking UDP
receive path used for keep alive responses. Keep alive responses continue to be
handled by keep alive logic. Adapter event packets are detected with
`bt_joy.protocol.is_adapter_event`, decoded with
`bt_joy.protocol.unpack_adapter_event`, and dispatched to the configured
`PluginHandler`.

The default handler plugin is `server_events_stdout`, which prints this stable
line format:

```text
server_event seq=<sequence> timestamp_us=<timestamp_us> name=<name> payload=<payload_json>
```

Malformed adapter event packets are logged and dropped without stopping the run
loop. Unknown packets that are neither keep alive responses nor adapter event
packets are ignored.

Server event plugins are Python runtime plugins loaded from `.py` files. The
built-in alias is `server_events_stdout`. Each plugin module must expose a
no-argument `register()` function that returns a class implementing the client
`PluginHandler`
protocol.

```mermaid
sequenceDiagram
    participant App as ClientApplication
    participant Transport as PacketTransport
    participant Protocol as bt_joy.protocol
    participant KeepAlive as KeepAliveService
    participant Handler as PluginHandler

    App->>Transport: receive_available()
    Transport-->>App: UDP packets

    loop for each received packet
        alt keep alive response
            App->>Protocol: unpack_keepalive_response(packet)
            Protocol-->>App: keep alive fields
            App->>KeepAlive: observe_response(packet, now)
        else adapter event packet
            App->>Protocol: unpack_adapter_event(packet)
            alt adapter event decodes
                Protocol-->>App: sequence, timestamp_us, name, payload
                App->>Handler: handle_event(sequence, timestamp_us, name, payload)
            else adapter event malformed
                Protocol-->>App: ValueError
                App->>App: log warning and drop packet
            end
        else unknown packet
            App->>App: ignore packet
        end
    end
```


### channel mapping

The channel mapping file is a YAML mapping with top-level `joystick_mapping`
and `channels` fields. Each channel list item creates one output channel, in
order, and is parsed into a `ChannelConfig`. The mapper supports `axis`,
`button`, and `constant` sources. The JSON Schema for editor validation is in
`docs/mapping.schema.json`.

`joystick_mapping` selects preset validation for the first four control
channels. Missing `joystick_mapping` means `custom`.

| Value | Validation |
| --- | --- |
| `custom` | Do not validate preset channel order. |
| `AETR1234` | First four channels must be `roll`, `pitch`, `throttle`, `yaw`. |
| `TAER1234` | First four channels must be `throttle`, `roll`, `pitch`, `yaw`. |
| `RETA1234` | First four channels must be `yaw`, `pitch`, `throttle`, `roll`. |

| Field | Type | Required | Default | Applies to | Description |
| --- | --- | --- | --- | --- | --- |
| `joystick_mapping` | string | no | `custom` | file root | Preset mapping validation mode: `custom`, `AETR1234`, `TAER1234`, or `RETA1234`. |
| `channels` | list | no | `[]` | file root | Ordered list of output channel definitions. Each entry becomes one packed channel value. |
| `name` | string | no | `ch<N>` | all channel entries | Human-readable channel name used in logs/debug output. |
| `source` | string | yes | none | all channel entries | Input source for the channel. Must be `axis`, `button`, or `constant`. |
| `index` | integer | yes for `axis` and `button` | none | `axis`, `button` | Joystick axis or button index as reported by the Linux joystick device. Missing axes/buttons read as `0`. |
| `value` | integer | yes for `constant` | none | `constant` | Fixed channel value. Clamped to `0..65535`. |
| `in_min` | integer | no | `-32767` | `axis` | Raw axis value that maps to the low output side. |
| `in_max` | integer | no | `32767` | `axis` | Raw axis value that maps to the high output side. Must differ from `in_min`. |
| `out_min` | integer | no | `1000` | `axis` | Output value when the normalized axis is at its low end. |
| `out_max` | integer | no | `2000` | `axis` | Output value when the normalized axis is at its high end. |
| `deadband` | float | no | `0.0` | `axis` | Centered output-value width to snap to the output center. With output `1000..2000`, `100` means `+-50` around `1500`. |
| `invert` | boolean | no | `false` | `axis` | Flips the signed axis direction before output scaling. |
| `off` | integer | no | `1000` | `button` | Output value when the button is released. Clamped to `0..65535`. |
| `on` | integer | no | `2000` | `button` | Output value when the button is pressed. Clamped to `0..65535`. |

Example `mapping.yaml`:

```yaml
joystick_mapping: AETR1234
channels:
  - name: roll
    source: axis
    index: 0
    in_min: -32767
    in_max: 32767
    out_min: 1000
    out_max: 2000
    deadband: 100

  - name: pitch
    source: axis
    index: 1
    invert: true

  - name: throttle
    source: axis
    index: 2
    in_min: -32767
    in_max: 32767
    out_min: 1000
    out_max: 2000

  - name: arm
    source: button
    index: 0
    "off": 1000
    "on": 2000

  - name: aux2
    source: constant
    value: 1500
```

```mermaid
flowchart TD
    A["mapping.yaml"] --> M["joystick_mapping<br/>custom / AETR1234 / TAER1234 / RETA1234"]
    A --> B["channels[]"]
    M --> P["preset validation<br/>first four channel names"]
    B --> C{"source"}

    C -->|axis| D["axis channel<br/>requires: index<br/>optional: in_min, in_max, out_min, out_max, deadband, invert"]
    C -->|button| E["button channel<br/>requires: index<br/>optional: off, on"]
    C -->|constant| F["constant channel<br/>requires: value"]

    B --> G["common optional field: name"]
```

### Application config

The application config is a YAML file loaded by the client and then overridden
by CLI arguments when provided. It wires the joystick input adapter, mapping
file, UDP transport, keep alive behavior, alert thresholds, and notification
publisher used by the `run`, `show`, and `dump_config` commands.

```yaml
server_event_handler:
  module: server_events_stdout
  config: {}
```

| Field | Type | Required | CLI override | Description |
| --- | --- | --- | --- | --- |
| `device_path` | string | yes for `run` and `show` | `-d` | Linux joystick input device path read by the joystick input adapter. |
| `mapping_path` | string | yes for `run` and `show` | none documented | Path to the channel mapping YAML file described in the channel mapping section. |
| `poll_rate_hz` | number | yes for `run` and `show` | `-f` | Joystick read loop frequency. The client reads input, maps channels, and sends channel packets at this rate. |
| `server_host` | string | yes for `run` | none documented | UDP server host or address that receives joystick data packets and keep alive pings. |
| `server_port` | integer | yes for `run` | none documented | UDP server port used by the packet transport. |
| `keep_alive_rate_hz` | number | yes for `run` | `-k` | Frequency for sending keep alive ping packets that contain the client timestamp. |
| `keep_alive_timeout_sec` | number | yes for `run` | `-t` | Time without a UDP keep alive echo or MAVLink server heartbeat before the client reports `joystick.no_server`. |
| `high_latency_threshold_ms` | number | no | none documented | Round trip latency threshold for publishing the `joystick.high_latency` warning. |
| `notification_publisher` | string, mapping, or list | no | `console` | Notification publisher plugin or plugins used for joystick alert events. |
| `server_event_handler` | mapping or string | no | none documented | Server adapter event runtime plugin. The mapping form uses `module` and `config`; the legacy string alias `server_events_stdout` is still accepted. |
| `log_level` | string | no | `--log-level` | Diagnostic log verbosity. Allowed values are `TRACE`, `DEBUG`, `INFO`, `SUCCESS`, `WARNING`, `ERROR`, and `CRITICAL`. |
| `joystick_name` | string | no | none documented | Expected joystick device name. When set, the client validates the connected hardware before using the mapping file. |


## entities

The client application uses dataclasses for immutable configuration records and
small runtime state containers.

| Entity | Module | Description |
| --- | --- | --- |
| `ChannelConfig` | `bt_joy.client.config` | One joystick-to-RC channel mapping, including source input, scaling, switch values, deadband, and inversion. |
| `UdpConfig` | `bt_joy.client.config` | UDP host and port used by the joystick client sender. |
| `KeepaliveRttWarningConfig` | `bt_joy.client.config` | Threshold, window, count, and cooldown settings for high keep alive RTT warnings. |
| `JoyConfig` | `bt_joy.client.config` | Full joystick client configuration loaded from YAML and optional mapping files. |
| `JoystickState` | `bt_joy.client.joystick` | Latest raw axis and button values read from the Linux joystick device. |
| `_KeepaliveRttWarningState` | `bt_joy.client.runner` | Runtime history for high RTT events and the most recent warning time. |
| `_RunnerState` | `bt_joy.client.runner` | Runtime counters, pending keep alive requests, warning state, and log throttling for the client loop. |


## packet data

All UDP packets use little-endian binary fields and end with a `uint32` CRC32
computed over every preceding byte in the packet body.

### joystick channel packet

The client sends one joystick channel packet on each poll tick when mapping
output is enabled.

| Field | Type | Description |
| --- | --- | --- |
| `magic` | 4 bytes | Packet marker, always `BTJY`. |
| `version` | `uint8` | Protocol version, currently `1`. |
| `sequence` | `uint32` | Client channel frame counter. It increments after each successful send and wraps at `0xffffffff`. |
| `timestamp_us` | `uint64` | Client send timestamp in microseconds. |
| `channel_count` | `uint8` | Number of RC channel values in the payload. |
| `channels` | `uint16[channel_count]` | Mapped RC channel values. Values are clamped to the unsigned 16-bit range before packing. |
| `crc32` | `uint32` | CRC32 of the packet body before this field. |

The server validates the CRC, magic, version, and channel payload length before
passing the frame to the controller. Invalid packets are ignored.

### keep alive packets

Keep alive packets are independent from joystick channel packets. The client
sends requests at the configured keep alive interval, tracks each request by
sequence number, and reports a timeout when no valid echo arrives before the
configured deadline.

Keep alive request:

| Field | Type | Description |
| --- | --- | --- |
| `magic` | 4 bytes | Packet marker, always `BTKA`. |
| `version` | `uint8` | Protocol version, currently `1`. |
| `sequence` | `uint32` | Client keep alive counter. It increments after each send attempt and wraps at `0xffffffff`. |
| `client_sent_at_us` | `uint64` | Client timestamp in microseconds. |
| `crc32` | `uint32` | CRC32 of the packet body before this field. |

Keep alive response:

| Field | Type | Description |
| --- | --- | --- |
| `magic` | 4 bytes | Packet marker, always `BTKR`. |
| `version` | `uint8` | Protocol version, currently `1`. |
| `sequence` | `uint32` | Echoed request sequence. |
| `client_sent_at_us` | `uint64` | Echoed client send timestamp. |
| `server_received_at_us` | `uint64` | Server timestamp when the request was received. |
| `server_delay_us` | `uint64` | `max(0, server_received_at_us - client_sent_at_us)`. |
| `crc32` | `uint32` | CRC32 of the packet body before this field. |

The client accepts a keep alive response only when the sequence is pending and
the echoed client timestamp matches the original request. It calculates round
trip time from the current client timestamp minus `client_sent_at_us`, logs high
latency according to the configured warning policy, and removes timed-out
requests from the pending table.

### server adapter event packet

Server adapter event packets are asynchronous UDP packets emitted by the server
when adapter stream-back is enabled. The server encodes them with
`bt_joy.protocol` using the `BTSE` packet marker. The client does not acknowledge
or retry these packets; it logs decoded events to stdout and drops malformed or
unrecognized packets.

| Field | Type | Description |
| --- | --- | --- |
| `magic` | 4 bytes | Packet marker, always `BTSE`. |
| `version` | `uint8` | Protocol version, currently `1`. |
| `sequence` | `uint32` | Server adapter event counter. |
| `timestamp_us` | `uint64` | Server event packet timestamp in microseconds. |
| `name_length` | `uint8` | UTF-8 byte length of the adapter event name. |
| `payload_length` | `uint16` | UTF-8 byte length of the JSON payload. |
| `name` | bytes | Adapter event name, for example `mock_status`. |
| `severity` | byte | severity level info, warning, error |
| `payload` | bytes | Compact JSON object payload. |
| `crc32` | `uint32` | CRC32 of the packet body before this field. |


## Errors

Client-side errors are split into configuration/startup failures, joystick
availability failures, UDP transport failures, channel mapping failures, and
keep alive response failures.

| Area | Error or exception | When it happens | Handling |
| --- | --- | --- | --- |
| Configuration file | `OSError`, `yaml.YAMLError` | The client config or mapping file cannot be opened or parsed as YAML. | Treat as startup fatal. Let Click print the exception, fix the path or YAML syntax, and restart the client. |
| Configuration shape | `ValueError` from `load_config`, `load_mapping`, `parse_config`, or `parse_mapping` | YAML root, `udp`, `keepalive_rtt_warning`, or `channels` has the wrong type; `joystick_mapping` is not `custom`, `AETR1234`, `TAER1234`, or `RETA1234`; a preset mapping has the wrong first-four channel order; a channel is not a mapping; channel `source` is not `axis`, `button`, or `constant`; required `index` or `value` is missing. | Treat as startup fatal. Correct the YAML and restart. |
| Runtime options | `ValueError` from `run` | `poll_hz <= 0`, `keepalive_interval < 0`, `keepalive_timeout <= 0`, or `joystick_reconnect_interval < 0`. | Treat as startup fatal. Correct the CLI override or client YAML. |
| Keep alive warning policy | `ValueError` from `_validate_keepalive_rtt_warning_config` | `threshold_ms < 0`, `window_s <= 0`, `count <= 0`, or `cooldown_s < 0`. | Treat as startup fatal. Correct `keepalive_rtt_warning` in the client YAML. |
| Joystick open | `JoystickOpenError` wrapping `FileNotFoundError`, `PermissionError`, or another `OSError` | `/dev/input/js*` is missing, permission is denied, the device cannot be opened, or the joystick name cannot be read. | During initial CLI startup, report a `ClickException` with device/config guidance. In the runtime loop, log `joystick unavailable` and retry after `joystick_reconnect_interval` while keep alive checks continue. |
| Joystick identity | `JoystickNameMismatchError` | `expected_name` is set and the connected joystick reports a different name. | During initial CLI startup, report a `ClickException` with `expected_name` and `--device` guidance. In the runtime loop, this should be treated like an unavailable joystick: close the device, log the mismatch, and retry after `joystick_reconnect_interval`. |
| Joystick read | `JoystickReadError` wrapping `OSError` from `select` or `read` | A connected joystick disappears, closes, or becomes unreadable while polling. | Log `joystick unavailable`, leave the connected loop, close the reader, and retry after `joystick_reconnect_interval` while keep alive checks continue. |
| Joystick reader misuse | `RuntimeError("JoystickReader is not open")` | Code calls `poll` before opening the reader or after closing it. | Treat as a programming error. Keep reader access inside its context manager. |
| UDP sender misuse | `RuntimeError("UdpSender is not open")` | Code calls `send` or `receive_available` before opening the sender or after closing it. | Treat as a programming error. Keep UDP access inside the sender context manager. |
| UDP frame send | `OSError` from `UdpSender.send` while sending joystick frames. | The destination network is unreachable, socket send fails, or the OS rejects the packet. | Log `joystick frame seq=<n> send failed` at error level, throttled to once every 5 seconds. Do not advance the frame sequence on failed send. Continue polling and retry on the next loop. |
| UDP keep alive send | `OSError` from `UdpSender.send` while sending keep alive requests. | The destination network is unreachable, socket send fails, or the OS rejects the packet. | Log `keepalive seq=<n> send failed` at error level, throttled to once every 5 seconds. Do not add the request to the pending table. Advance the keep alive sequence and retry at the next interval. |
| Channel mapping | `ValueError` from `map_channels` | A channel source reaches runtime with an unsupported value, or an axis channel has equal `in_min` and `in_max`. | Treat as configuration fatal. Correct the mapping YAML; these should normally be caught before the run loop by config validation or tests. |
| Joystick frame packing | `ValueError("A frame can contain at most 255 channels")` | More than 255 RC channels are configured. | Treat as configuration fatal. Reduce the mapping to at most 255 channels. |
| Keep alive response parse | `ValueError` from `unpack_keepalive_response` | A received keep alive response is too short, has a bad CRC, wrong size, wrong magic, or unsupported protocol version. | Log `invalid keepalive response` with sender address, byte count, and parse error. Drop the packet and continue. |
| Keep alive unexpected response | No exception; pending sequence lookup fails. | Response sequence is unknown, already timed out, duplicated, or from an unexpected sender. | Log `unexpected or late response`, drop it, and continue. |
| Keep alive timestamp mismatch | No exception; echoed timestamp differs from the pending request. | Response sequence matches but `client_sent_at_us` does not match the original request. | Log `response timestamp mismatch`, drop it, and continue. |
| Keep alive timeout | No exception; pending deadline expires. | No valid server response arrives before `keepalive_timeout`. | Log `keepalive seq=<n> timed out`, remove the pending request, and continue. |
| Keep alive high latency | No exception; RTT warning policy threshold is exceeded. | Enough high round-trip samples occur inside the configured window and outside cooldown. | Log the keep alive result at warning level. Otherwise log normal responses at debug level. |
| Calibration input detection | `CalibrationError` | No input changed enough, multiple axes changed by the same amount, or multiple buttons changed. | Print the calibration error and retry the current channel prompt. |
| Calibration joystick access | `JoystickOpenError`, `JoystickReadError`, or `JoystickNameMismatchError` from `JoystickReader` | The joystick is unavailable or unreadable during calibration. | Treat as calibration fatal. Reconnect or fix permissions/device selection, then rerun calibration. |
| Calibration output | `OSError` | The calibration output directory or YAML files cannot be created or written. | Treat as calibration fatal. Fix output path permissions or disk state, then rerun calibration. |
