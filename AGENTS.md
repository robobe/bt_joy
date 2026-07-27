# AGENTS.md

## Global Project Rules

- The selected programming language is Python.
- Follow pragmatic SOLID design.
- Keep code testable without joystick hardware, UDP sockets, or real files where possible.
- Separate CLI, configuration, joystick input, mapping, protocol encoding/decoding, transport, server state, and failsafe logic.
- Prefer composition over inheritance.
- Avoid global mutable state.
- Use type hints at public function, class, and module boundaries.
- Use dataclasses or Pydantic models for structured data.
- Keep business logic independent from `argparse`, YAML loading, sockets, files, and hardware devices.
- Use `typing.Protocol` for dependencies when multiple implementations or test doubles are expected.

## Architecture Boundary

The intended dependency direction is:

```text
CLI/config -> application wiring -> joystick input -> mapping -> protocol -> transport -> server state/failsafe
```

High-level logic should depend on small abstractions, not concrete hardware,
socket, file, or CLI implementations.

## Application Build Rules

- `main.py` is the application entrypoint.
- `main.py` should only start the application flow and wire objects together.
- CLI parsing belongs in a dedicated class.
- YAML configuration loading belongs in a dedicated class.
- CLI overrides and YAML configuration should be merged by a dedicated configuration builder or merger.
- Runtime configuration must be represented with Python dataclasses.
- Dataclasses should describe the validated application configuration, not raw untrusted input.
- Keep raw CLI arguments, raw YAML dictionaries, and validated runtime configuration as separate concepts.
- Do not let joystick input, UDP transport, mapping, or server logic parse CLI arguments or read YAML files directly.

The intended startup build flow is:

```mermaid
flowchart LR
    Main["main.py<br/>entrypoint"]
    CliParser["CLI parser class<br/>argparse/click boundary"]
    YamlLoader["YAML config loader class<br/>file boundary"]
    Merger["Config builder / merger<br/>YAML + CLI overrides"]
    Models["Dataclass configuration models<br/>validated runtime config"]
    App["Application runner<br/>client or server"]

    Main --> CliParser
    Main --> YamlLoader
    CliParser --> Merger
    YamlLoader --> Merger
    Merger --> Models
    Models --> App
```

Recommended Python model shape:

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class ClientConfig:
    device_path: str
    poll_rate_hz: int
    keep_alive_rate_hz: int
    keep_alive_timeout_sec: float
    server_host: str
    server_port: int


@dataclass(frozen=True)
class CliOptions:
    command: str
    config_path: str | None = None
    device_path: str | None = None
    poll_rate_hz: int | None = None
    keep_alive_rate_hz: int | None = None
    keep_alive_timeout_sec: float | None = None


@dataclass(frozen=True)
class RawYamlConfig:
    values: dict
```

`CliOptions` represents command-line input. `RawYamlConfig` represents file
input. `ClientConfig` represents the validated runtime configuration passed to
the application.

## SOLID Interpretation For This Project

- Single Responsibility: each class or module has one reason to change.
- Open/Closed: new joystick mappings, packet formats, transports, or failsafe handlers can be added without rewriting the core loop.
- Liskov Substitution: implementations of a protocol must behave consistently with that protocol.
- Interface Segregation: prefer small focused protocols over large base classes.
- Dependency Inversion: application logic depends on abstractions, while concrete adapters handle joystick devices, UDP sockets, files, and CLI.

## Python Software Architect

Responsibility:
Design the application structure before implementation. Enforce the project
boundaries and SOLID principles in a pragmatic Python style.

Rules:

- Use small modules with clear responsibilities.
- Separate transport, configuration, joystick input, mapping, protocol encoding/decoding, server state, and failsafe logic.
- Prefer dependency injection through constructors or function arguments.
- Use `typing.Protocol` when more than one implementation is expected, including test fakes.
- Do not create inheritance hierarchies unless there is a real polymorphic use case.
- Keep business logic independent from CLI, UDP sockets, YAML files, and joystick hardware.
- Design code so core logic can be unit-tested without joystick hardware or network sockets.

Review checklist:

- Can joystick input be tested with a fake input provider?
- Can UDP sending and receiving be replaced with a fake transport?
- Can mapping logic be tested with plain Python data?
- Can protocol encoding and decoding be tested without the client or server loop?
- Can failsafe behavior be tested without running the full application?
- Is the CLI only parsing arguments and wiring dependencies together?

## Python Implementation Agent

Responsibility:
Implement features according to the architecture and preserve testability.

Rules:

- Before coding, identify the responsibility of the module being changed.
- Do not mix CLI parsing, hardware reading, network transport, and business logic in one class.
- If a function needs hardware, sockets, or files, isolate that dependency behind a small adapter.
- Keep pure logic pure where possible.
- Add or update tests for mapping, validation, packet parsing, timeout, and failsafe behavior.
- Prefer constructor or function-argument dependency injection over importing concrete dependencies deep inside business logic.
- Prefer composition over inheritance.
- Use type hints for public functions and class boundaries.

## Code Review Agent

Responsibility:
Review Python code for correctness, maintainability, testability, and SOLID design.

Check for:

- Classes or modules with more than one responsibility.
- Business logic coupled directly to `argparse`, sockets, YAML, files, or joystick devices.
- Hard-coded dependencies that prevent testing.
- Large interfaces or abstract classes with unrelated methods.
- Inheritance used where composition would be simpler.
- Protocol implementations that do not behave consistently.
- Missing tests for mapping, packet parsing, timeout, and failsafe behavior.
- CLI code doing more than parsing arguments and wiring dependencies.


## Python Package Choices

Use `loguru` for application logging and `click` for command-line interfaces.

- `loguru`: preferred for runtime logs because it gives simple structured-style logging, levels, formatting, and file/console sinks with very little setup.
- `click`: preferred for CLI commands because it is mature, decorator-based, supports nested commands, typed options, help text, and validation.

Keep these as project dependencies in `pyproject.toml`:

```toml
dependencies = [
  "click",
  "loguru",
  "pyyaml",
  "jsonschema"
]
```