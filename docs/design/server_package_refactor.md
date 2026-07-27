# Server Package Refactor

## Summary

Refactor `bt_joy/server` so the top level contains only `__init__.py`, `main.py`, and `cli.py`. Move server responsibilities into focused subpackages without compatibility shims. This is an internal import-path refactor with no behavior changes to `bt-joy-server`.

## Target Layout

```text
bt_joy/server/
  __init__.py
  main.py
  cli.py

  commands/
    __init__.py
    run.py
    dump_config.py
    version.py

  common/
    __init__.py
    errors.py

  config/
    __init__.py
    builder.py
    loader.py
    models.py

  runtime/
    __init__.py
    app.py
    clock.py
    ports.py
    transport.py

  adapters/
    __init__.py
    loader.py
    mock.py
    zmq.py

  mavlink/
    __init__.py
    listener.py
    models.py

  example/
    __init__.py
    embedded_server.py
```

## Key Changes

- Update `main.py` to import command modules from `bt_joy.server.commands`.
- Update `cli.py` to import CLI dataclasses from `bt_joy.server.config.models` and errors from `bt_joy.server.common.errors`.
- Split current `server_app.py` into runtime app, clock, transport, and ports modules.
- Move adapter loading into `bt_joy/server/adapters/loader.py`; keep concrete adapters in the same package.
- Update all server tests, examples, and docs to use the new import paths.
- Do not keep top-level compatibility shims for old imports like `bt_joy.server.models` or `bt_joy.server.command_run`.

## Test Plan

- Update existing server tests to import and patch new paths.
- Add one package-structure test asserting top-level server Python files are only `__init__.py`, `main.py`, and `cli.py`.
- Run targeted server tests:

```bash
PYTHONPATH=. pytest tests/test_server_app.py tests/test_server_adapter_loader.py tests/test_server_redesign_main.py tests/test_server_embedded_example.py -q
```

- Run full suite:

```bash
PYTHONPATH=. pytest -q
```

## Assumptions

- This refactor intentionally breaks internal old import paths.
- Public command-line behavior remains unchanged.
- Existing `bt_joy/server/mavlink/` stays as the server-side MAVLink package.
