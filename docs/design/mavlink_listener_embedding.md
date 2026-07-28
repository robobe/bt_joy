# Embedding The MAVLink Listener

## Summary

`MavlinkServerListener` is an importable service object. Another Python
application can construct it with `MavlinkServerConfig`, register callbacks, and
run it in its own thread. The host application owns startup, shutdown, logging,
and any handoff from listener callbacks to the main application thread.

## Install And Imports

Install with the optional MAVLink dependency:

```bash
pip install "bt-joy[mavlink]"
```

Use the server MAVLink package exports:

```python
from bt_joy.server.mavlink import (
    CommunicationResumedEvent,
    CommunicationTimeoutStage,
    MavlinkServerConfig,
    MavlinkServerListener,
    NoCommunicationEvent,
    RcChannelsOverrideEvent,
)
```

## Configuration

Create `MavlinkServerConfig` directly when embedding:

```python
config = MavlinkServerConfig(
    connection="udpin:0.0.0.0:14550",
    source_system=254,
    source_component=0,
    heartbeat_rate_hz=1.0,
    communication_timeout_stage1_s=1.0,
    communication_timeout_stage2_s=5.0,
    receive_timeout_s=0.05,
    channel_count=18,
)
```

Equivalent YAML values, if the host application loads its own config:

```yaml
mavlink_listener:
  connection: udpin:0.0.0.0:14550
  source_system: 254
  source_component: 0
  heartbeat_rate_hz: 1.0
  communication_timeout_stage1_s: 1.0
  communication_timeout_stage2_s: 5.0
  receive_timeout_s: 0.05
  channel_count: 18
```

`connection` is passed to `pymavlink.mavutil.mavlink_connection`. For the
current client default, use `udpin:0.0.0.0:14550` on the server side and
`udpout:<server-host>:14550` on the client side.

## Callback Registration

Register all three callbacks when constructing the listener:

```python
def on_rc_channels_override(event: RcChannelsOverrideEvent) -> None:
    print(
        "rc",
        event.channels,
        "target",
        event.target_system,
        event.target_component,
        "source",
        event.source_system,
        event.source_component,
    )


def on_no_communication(event: NoCommunicationEvent) -> None:
    if event.stage == CommunicationTimeoutStage.STAGE1:
        print("warning: rc stream timeout")
    else:
        print("error: rc stream timeout")


def on_communication_resumed(event: CommunicationResumedEvent) -> None:
    print("rc stream resumed after", event.previous_stage.value)


listener = MavlinkServerListener(
    config=config,
    on_rc_channels_override=on_rc_channels_override,
    on_no_communication=on_no_communication,
    on_communication_resumed=on_communication_resumed,
)
```

Callback behavior:

- `on_rc_channels_override` receives every valid `RC_CHANNELS_OVERRIDE`.
- `event.channels` is a tuple of `channel_count` integers, normally 18.
- `on_no_communication` fires once for stage1 and once for stage2 per RC outage.
- `on_communication_resumed` fires once when RC messages return after stage1 or stage2.
- Incoming `HEARTBEAT` can start server heartbeat output, but it does not refresh RC timeout.

Callbacks run on the listener thread. If the host app has a UI loop, ROS loop,
asyncio loop, or shared state, callbacks should push events into a thread-safe
queue instead of mutating application state directly.

## Threaded Service Wrapper

Use a small owner class in the host application:

```python
from collections.abc import Callable
import threading


class MavlinkListenerService:
    def __init__(
        self,
        config: MavlinkServerConfig,
        on_rc: Callable[[RcChannelsOverrideEvent], None],
        on_timeout: Callable[[NoCommunicationEvent], None],
        on_resume: Callable[[CommunicationResumedEvent], None],
    ) -> None:
        self.listener = MavlinkServerListener(
            config=config,
            on_rc_channels_override=on_rc,
            on_no_communication=on_timeout,
            on_communication_resumed=on_resume,
        )
        self.thread = threading.Thread(
            target=self.listener.run_forever,
            name="bt-joy-mavlink-listener",
            daemon=False,
        )

    def start(self) -> None:
        if self.thread.is_alive():
            return
        self.thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self.listener.stop()
        self.thread.join(timeout)
        if self.thread.is_alive():
            self.listener.close()
            self.thread.join(timeout)
```

The listener loop uses `receive_timeout_s`, so normal shutdown latency is bounded
by approximately `receive_timeout_s` plus scheduler overhead. `close()` is a
fallback for forcing the blocking receive to release during shutdown.

## Host Application Lifecycle

Start and stop the service from the host application's lifecycle hooks:

```python
service = MavlinkListenerService(
    config=config,
    on_rc=on_rc_channels_override,
    on_timeout=on_no_communication,
    on_resume=on_communication_resumed,
)

try:
    service.start()
    run_main_application_loop()
finally:
    service.stop()
```

For queue-based handoff:

```python
from queue import SimpleQueue

events: SimpleQueue[object] = SimpleQueue()

service = MavlinkListenerService(
    config=config,
    on_rc=events.put,
    on_timeout=events.put,
    on_resume=events.put,
)
```

The main application can then drain `events` from its own thread or loop.

## Operational Notes

- Timeout starts only after the first `RC_CHANNELS_OVERRIDE`.
- Stage2 timeout must be greater than stage1 timeout.
- Server heartbeat starts after the first valid `HEARTBEAT` or `RC_CHANNELS_OVERRIDE`.
- The listener closes its pymavlink connection when `run_forever()` exits.
- Use `source_system=254` and `source_component=0` unless the client is configured to expect a different server heartbeat source.

## Acceptance Checks

- Start service and verify the listener thread is alive.
- Send `RC_CHANNELS_OVERRIDE` and verify `on_rc_channels_override` receives a tuple with 18 values.
- Stop RC messages and verify stage1 then stage2 timeout callbacks fire.
- Resume RC messages and verify one resume callback fires.
- Send only `HEARTBEAT` and verify it does not refresh RC timeout.
- Stop service and verify the thread exits within the configured join timeout.
