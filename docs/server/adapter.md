# Server Adapter

Server adapters receive parsed joystick channel frames and execute the
application-specific output behavior. Add a new adapter when the server needs to
write channels to new hardware, publish them to another process, or expose
adapter status back to the client.

## Location and factory

Adapter modules can be loaded directly from a Python file path, or by a Python
import path. Use a file path when the adapter is a standalone `.py` file outside
the project and does not belong to an installed package.

Create a module file, for example `/opt/bt_joy_adapters/msp_adapter.py`, and
expose a `create_adapter` factory:

```python
from bt_joy.server.runtime.ports import AdapterEvent


class MyAdapter:
    def __init__(self, config: dict[str, object] | None = None) -> None:
        self.config = dict(config or {})
        self._events: list[AdapterEvent] = []

    def __enter__(self) -> "MyAdapter":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def name(self) -> str:
        return "my_adapter"

    def version(self) -> str:
        return "0.1.0"

    def startup_check(self) -> None:
        pass

    def write_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        pass

    def enter_failsafe(self, reason: str) -> None:
        pass

    def exit_failsafe(self) -> None:
        pass

    def tick(self) -> None:
        pass

    def drain_events(self) -> list[AdapterEvent]:
        events = list(self._events)
        self._events.clear()
        return events

    def close(self) -> None:
        pass


def create_adapter(config: dict[str, object] | None = None) -> MyAdapter:
    return MyAdapter(config)
```

The loader calls `create_adapter(adapter_config.config)` and validates that the
returned object has every required method.

## Methods to implement

`__enter__() -> ServerOutputAdapter`
: Open resources needed by the adapter, such as serial ports, sockets, files, or
  device handles. Return `self`.

`__exit__(*_exc: object) -> None`
: Release resources opened by `__enter__`. This method should be safe to call
  during shutdown after partial startup.

`name() -> str`
: Return a stable adapter name used in startup logs and diagnostics.

`version() -> str`
: Return the adapter implementation version used in startup logs.

`startup_check() -> None`
: Validate that the adapter can run before UDP processing starts. Raise an
  exception if required hardware, configuration, permissions, or downstream
  services are unavailable.

`write_channels(channels: list[int], sequence: int, timestamp_us: int) -> None`
: Handle one decoded joystick frame. `channels` contains the channel PWM values,
  `sequence` is the client frame sequence, and `timestamp_us` is the frame
  timestamp from the client packet.

`enter_failsafe(reason: str) -> None`
: Put the output side into its failsafe state. The server calls this when stream
  monitoring detects missing joystick data or missing client keep-alive traffic.
  `reason` identifies the timeout condition.

`exit_failsafe() -> None`
: Leave the failsafe state after valid joystick data resumes.

`tick() -> None`
: Run periodic non-blocking work. The server calls this during UDP receive
  timeouts and after processing packets. Keep this method fast so the receive
  loop is not delayed.

`drain_events() -> list[AdapterEvent]`
: Return adapter-originated events for optional stream-back to the latest client.
  Return an empty list when there is nothing to report. Use
  `AdapterEvent(name="event_name", payload={...})`; payload values must be JSON
  serializable.

## Configure the server to load the adapter

Add the adapter to the `adapters` section of the server YAML. The key is a local
configuration name, `module` is either a Python file path or import path, and
`config` is passed to `create_adapter`.

Absolute file path:

```yaml
adapters:
  msp:
    module: /opt/bt_joy_adapters/msp_adapter.py
    config:
      device: /dev/ttyUSB0
      baudrate: 115200
```

Relative file path:

```yaml
adapters:
  msp:
    module: adapters/msp_adapter.py
    config:
      device: /dev/ttyUSB0
      baudrate: 115200
```

Relative file paths resolve from the process current working directory. File
path adapters do not need to be installed packages and do not need to be on
`PYTHONPATH`.

Import path:

```yaml
adapters:
  msp:
    module: my_user_adapters.msp_adapter
    config:
      device: /dev/ttyUSB0
      baudrate: 115200
```

Import-path adapters must be importable by Python, usually because they are in
an installed package, in the project, or in a directory on `PYTHONPATH`.

The built-in mock adapter can be loaded with either
`bt_joy.server.adapters.mock` or the shorthand `mock`. The built-in ZMQ adapter
can be loaded with the shorthand `zmq`; install the optional `zmq` extra to use
its `pyzmq` and MessagePack dependencies.

Multiple adapters can be configured. The server loads each one, enters each
adapter context, and fans out `startup_check`, `write_channels`, failsafe,
`tick`, and `drain_events` calls to all loaded adapters.

ZMQ adapter example:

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

The ZMQ adapter publishes multipart `[topic, payload]` messages. `topic` is
UTF-8 and `payload` is MessagePack. Subscriber messages use the same framing and
are exposed as `zmq_external` adapter events.

Run the standalone ZMQ mock to inspect adapter telemetry and send mock external
events back to the adapter:

```bash
python3 bt_joy/examples/zmq_mock.py
```

The mock subscribes to `/tmp/bt_joy_server_pub.ipc`, prints `joystick.state` and
`joystick.failsafe` messages, and publishes `bt_joy.external` events to
`/tmp/bt_joy_external_pub.ipc`. Install the optional dependencies first:

```bash
pip install -e "bt_joy[zmq]"
```

Adapter event stream-back is controlled separately:

```yaml
adapter_event_stream:
  enabled: true
  interval_s: 1.0
```

When enabled, the server periodically calls `drain_events()` and sends returned
events to the most recent client as best-effort UDP adapter event packets.
