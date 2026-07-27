# Client Module Relations

This document summarizes the current `bt_joy.client` module boundaries and
runtime relationships.

## High-level module graph

```mermaid
flowchart TD
    User["bt-joy CLI"] --> Main["main.py<br/>entrypoint, logging, dispatcher"]
    Main --> Cli["cli.py<br/>Click parser only"]
    Main --> Loader["config_loader.py<br/>raw YAML loader"]
    Main --> Builder["config_builder.py<br/>merge CLI/YAML, validate ClientConfig"]
    Main --> Version["command_version.py"]
    Main --> Dump["command_dump_config.py"]
    Main --> Run["command_run.py"]
    Main --> Show["command_show.py"]
    Main --> CalibrationCmd["command_calibration.py"]

    Cli --> Models["models.py<br/>CliOptions"]
    Loader --> Models
    Builder --> Models
    Dump --> Builder

    Run --> MappingLoader["mapping_loader.py<br/>mapping YAML + schema validation"]
    Run --> App["client_app.py<br/>poll/send/keepalive loop"]
    Run --> Joystick["joystick_input.py<br/>Linux /dev/input/js reader"]
    Run --> Udp["udp_transport.py<br/>nonblocking UDP"]
    Run --> KeepAlive["keep_alive.py<br/>request/response tracking"]
    Run --> Alerts["alerts.py<br/>health events"]

    Show --> MappingLoader
    Show --> Mapping["mapping.py<br/>JoystickState -> channels"]
    Show --> Joystick

    CalibrationCmd --> Calibrate["calibrate.py<br/>learn controls, write YAML"]
    Calibrate --> Joystick

    App --> Mapping
    App --> KeepAlive
    App --> Alerts
    App --> Ports["ports.py<br/>runtime protocols"]
    App --> Protocol["bt_joy.protocol<br/>packet encode/decode"]
    KeepAlive --> Protocol
```

## Command flow

```mermaid
sequenceDiagram
    participant User
    participant CLI as cli.py
    participant Main as main.py
    participant Loader as config_loader.py
    participant Builder as config_builder.py
    participant Command as command_*.py

    User->>Main: bt-joy <command> [options]
    Main->>CLI: parse_cli_args(args)
    CLI-->>Main: CliOptions

    alt config-backed command
        Main->>Loader: load(config_path)
        Loader-->>Main: RawYamlConfig
        Main->>Builder: build(raw, options)
        Builder-->>Main: ClientConfig
        Main->>Main: configure logging from ClientConfig.log_level
    else version
        Main->>Main: configure logging from CliOptions.log_level or INFO
    end

    Main->>Command: execute(options, config)
```

## Runtime run flow

```mermaid
flowchart LR
    Run["command_run.py"] --> ML["MappingLoader.load(mapping_path)"]
    Run --> Reader["JoystickReader(device_path)"]
    Run --> Transport["UdpTransport(server_host, server_port)"]
    Run --> KA["KeepAliveService"]
    Run --> Monitor["JoystickAlertMonitor"]
    Run --> App["ClientApplication.run()"]

    App --> Poll["poll joystick"]
    Poll --> Map["map_channels()"]
    Map --> Frame["pack_frame()"]
    Frame --> Send["UDP send"]
    App --> Ping["keepalive request"]
    Ping --> Send
    App --> Receive["receive_available()"]
    Receive --> Echo["unpack_keepalive_response()"]
    Echo --> Monitor
```

## Boundary rules

- `cli.py` is the only client module that imports Click.
- `main.py` owns application wiring: parse, load config, build config, configure
  logging, and dispatch.
- Command modules own command behavior and user-facing command output.
- YAML loading and config validation are separated into `config_loader.py` and
  `config_builder.py`.
- Runtime business logic is concentrated in `client_app.py` and depends on
  protocol-style adapters from `ports.py`.
- Hardware and network side effects stay behind `joystick_input.py` and
  `udp_transport.py`.
