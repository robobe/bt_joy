# Mapping YAML

`mapping.yaml` defines the ordered channel values produced from joystick axes,
buttons, and constants. The client loads the file referenced by
`mapping_path` in the client config, then sends the mapped channel list in that
same order.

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

  - name: arm
    source: button
    index: 3
    off: 1000
    on: 2000

  - name: mode
    source: constant
    value: 1500
```

## Top-level fields

| Field | Required | Default | Description |
| --- | --- | --- | --- |
| `joystick_mapping` | No | `custom` | Optional preset validation for the first four channel names. Allowed values are `custom`, `AETR1234`, `TAER1234`, and `RETA1234`. |
| `channels` | No | `[]` | Ordered list of channel definitions. Each item creates one output channel. |

Preset mappings validate the names of the first four channels:

| Preset | Required first channels |
| --- | --- |
| `AETR1234` | `roll`, `pitch`, `throttle`, `yaw` |
| `TAER1234` | `throttle`, `roll`, `pitch`, `yaw` |
| `RETA1234` | `yaw`, `pitch`, `throttle`, `roll` |
| `custom` | No channel-name order validation |

## Channel fields

Every channel requires `source`, which must be one of `axis`, `button`, or
`constant`. Unknown fields are rejected.

| Field | Applies to | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `name` | all | No | `chN` | Human-readable name used in logs and preset validation. |
| `source` | all | Yes | | Channel input type: `axis`, `button`, or `constant`. |
| `index` | `axis`, `button` | Yes | | Zero-based joystick axis or button index. Use tools such as `jstest` or `bt-joy show` to identify indexes. |
| `value` | `constant` | Yes | | Fixed output value. Must be `0..65535`. |
| `in_min` | `axis` | No | `-32767` | Raw axis value that maps to the low output side. |
| `in_max` | `axis` | No | `32767` | Raw axis value that maps to the high output side. Must differ from `in_min`. |
| `out_min` | `axis` | No | `1000` | Output value at the low end of the normalized axis. Must be `0..65535`. |
| `out_max` | `axis` | No | `2000` | Output value at the high end of the normalized axis. Must be `0..65535`. |
| `deadband` | `axis` | No | `0.0` | Centered output-value width to snap to the output center. For `out_min: 1000` and `out_max: 2000`, `deadband: 100` snaps `1450..1550` to `1500`. |
| `invert` | `axis` | No | `false` | Flips the signed axis direction before output scaling. |
| `off` | `button` | No | `1000` | Output value when the button is released. Must be `0..65535`. |
| `on` | `button` | No | `2000` | Output value when the button is pressed. Must be `0..65535`. |

Axis channels scale the raw joystick value from `in_min..in_max` into
`out_min..out_max`. Button channels output either `off` or `on`. Constant
channels always output `value`. If a configured axis or button index is missing
from the current joystick state, the mapper reads it as `0`.
