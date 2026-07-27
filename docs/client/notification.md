# Notification Publisher

`notification_publisher` selects one or more runtime plugins that receive client
health notifications. The client keeps alert detection in its joystick,
keep-alive, and latency logic, then hands each alert transition to a publisher
plugin. This keeps delivery replaceable without changing the client loop.

Built-in plugins:

| plugin | behavior |
|---|---|
| `console` | Writes notification events to the client log. |
| `notify2` | Sends Linux desktop notifications through `notify2`. |

Tests and diagnostics can use an in-memory publisher to collect the same events
without writing to the console.

Configuration can use the legacy single-name form:

```yaml
notification_publisher: console
```

or a list of plugins:

```yaml
notification_publisher:
  - console
  - module: notify2
    config:
      app_name: bt-joy
      timeout_ms: 5000
      icon_by_severity:
        error: dialog-error
        warning: dialog-warning
        info: dialog-information
```

Each plugin receives the same notification. If one plugin fails while publishing
an alert, the client logs that failure and continues calling the remaining
plugins.

Each notification is a structured joystick alert with:

| field | meaning |
|---|---|
| `subject` | Stable alert name, such as `joystick.disconnected`. |
| `severity` | Alert level, usually `warning` or `error`. |
| `message` | Human-readable status text. |
| `active` | `true` when the alert starts, `false` when it clears. |
| `client_time_sec` | Client timestamp for the transition. |
| `details` | Optional structured values, such as keep-alive sequence or latency. |

Custom notification plugins are Python runtime plugins. Each module must define
`register()` with no required arguments. `register()` returns a class with
`setup(config)`, context-manager methods, `name()`, `version()`, and
`publish(event)`.

The `notify2` plugin uses `event.subject` as the title by default and
`event.message` as the body. Set `title` in the plugin config to use a fixed
title for every desktop notification.

The alert monitor publishes only state changes. For example, a disconnected
joystick produces one active `joystick.disconnected` notification, not one event
on every failed read. When input recovers, it publishes the same subject with
`active` set to `false`.

Current notification subjects:

| subject | trigger | clears when |
|---|---|---|
| `joystick.disconnected` | Joystick input is missing, closed, or unreadable. | Joystick input reads successfully again. |
| `joystick.no_server` | No keep-alive echo arrives before the configured timeout. | A keep-alive response is received. |
| `joystick.high_latency` | Keep-alive round-trip time exceeds the configured threshold. | Latency returns below the threshold. |
