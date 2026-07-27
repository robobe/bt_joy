# MAVLink Server Listener Module

## Summary

Create an importable Python module under `bt_joy/server/mavlink/` that listens for MAVLink `RC_CHANNELS_OVERRIDE` and `HEARTBEAT` messages over a `pymavlink` `udpin:` connection. The module is not a CLI entrypoint; another Python module can instantiate it, pass callbacks, and call `run_forever()`. It emits callbacks for RC override received, staged no-RC-communication timeouts, and RC communication resumed. After the first valid client message, the server starts sending periodic MAVLink heartbeat.

References:

- https://mavlink.io/en/messages/common.html#RC_CHANNELS_OVERRIDE
- https://mavlink.io/en/messages/common.html#HEARTBEAT
- https://mavlink.io/en/mavgen_python/#setting-up-a-connection

## Key Changes

- Add `bt_joy/server/mavlink/listener.py` with `MavlinkServerListener`, blocking `run_forever()`, `stop()`, `close()`, injected callbacks, and optional injected connection factory and clock for tests.
- Add `bt_joy/server/mavlink/models.py` with `MavlinkServerConfig`, `RcChannelsOverrideEvent`, `NoCommunicationEvent`, `CommunicationResumedEvent`, and `CommunicationTimeoutStage`.
- Keep `bt_joy/mavlink/server.py` as a temporary compatibility shim for older imports.
- Keep generic MAVLink helpers, such as heartbeat cadence and RC override utilities, under `bt_joy/mavlink/`.
- Configure pymavlink for a MAVLink 2 `common` dialect, then listen with `pymavlink.mavutil.mavlink_connection(config.connection, source_system=..., source_component=..., dialect="common")`.
- Treat valid `RC_CHANNELS_OVERRIDE` or `HEARTBEAT` messages as enough to start server heartbeat output.
- Treat only valid `RC_CHANNELS_OVERRIDE` messages as RC communication for timeout and resume state.
- Parse up to `channel_count` RC override fields, defaulting missing fields to `0`.
- Start server heartbeat only after the first valid client message.
- Fire stage1 and stage2 no-RC-communication timeout events once per outage, then fire one resume event when RC communication recovers.
- Configure stage1 with `communication_timeout_stage1_s` and stage2 with `communication_timeout_stage2_s`; keep `communication_timeout_s` as a stage1 compatibility alias.

## Event Shape

Preferred imports:

```python
from bt_joy.server.mavlink.listener import MavlinkServerListener
from bt_joy.server.mavlink.models import MavlinkServerConfig
```

```python
class RcChannelsOverrideEvent(NamedTuple):
    channels: tuple[int, ...]
    target_system: int
    target_component: int
    source_system: int
    source_component: int
    received_at: float

class NoCommunicationEvent(NamedTuple):
    last_seen_at: float | None
    timeout_s: float
    detected_at: float
    stage: CommunicationTimeoutStage

class CommunicationResumedEvent(NamedTuple):
    last_seen_at: float | None
    resumed_at: float
    previous_stage: CommunicationTimeoutStage

@dataclass(frozen=True)
class MavlinkServerConfig:
    connection: str = "udpin:0.0.0.0:14550"
    source_system: int = 254
    source_component: int = 0
    heartbeat_rate_hz: float = 1.0
    communication_timeout_stage1_s: float = 1.0
    communication_timeout_stage2_s: float = 5.0
    receive_timeout_s: float = 0.05
    channel_count: int = 18
```

## Test Plan

- Unit test RC override parsing from fake MAVLink messages into `RcChannelsOverrideEvent`.
- Unit test missing RC override fields are zero-padded.
- Unit test heartbeat messages do not start or refresh RC timeout.
- Unit test heartbeat messages do not fire resume after RC timeout.
- Unit test RC override messages refresh communication timeout and invoke the RC callback.
- Unit test stage1 no-communication callback fires once per outage.
- Unit test stage2 no-communication callback fires once after stage1.
- Unit test communication recovery fires one resume event with the previous timeout stage.
- Unit test communication recovery clears timeout state.
- Unit test heartbeat is not sent before first valid client message.
- Unit test heartbeat is sent at configured cadence after first valid client message.
- Unit test `run_forever()` exits when `stop()` is called or when fake connection raises `KeyboardInterrupt`.

## Assumptions

- This is a new importable MAVLink server listener, not a change to the existing `bt_joy/server` UDP server behavior.
- `pymavlink` remains an optional dependency under `bt-joy[mavlink]`.
- The selected event shape is `NamedTuple`.
- Communication timeout is refreshed only by valid `RC_CHANNELS_OVERRIDE`; `HEARTBEAT` is used only for MAVLink heartbeat exchange state.
