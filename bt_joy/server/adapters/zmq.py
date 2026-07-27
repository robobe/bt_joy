"""ZMQ output adapter for server joystick telemetry and external events."""

from __future__ import annotations

from collections import deque
import logging
from typing import Any

VERSION = "0.1.0"

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy.server.runtime.ports import AdapterEvent


DEFAULT_PUBLISH_ENDPOINT = "/tmp/bt_joy_server_pub.ipc"
DEFAULT_SUBSCRIBE_ENDPOINT = "/tmp/bt_joy_external_pub.ipc"
DEFAULT_EXTERNAL_TOPIC = "bt_joy.external"
DEFAULT_JOYSTICK_TOPIC = "joystick.state"
DEFAULT_FAILSAFE_TOPIC = "joystick.failsafe"


class ZmqOutputAdapter:
    """Publish joystick output over ZMQ and queue inbound external events."""

    def __init__(self, config: dict[str, object] | None = None) -> None:
        self.config = dict(config or {})
        publish_config = _mapping(self.config.get("publish"))
        subscribe_config = _mapping(self.config.get("subscribe"))

        publish_topics = _mapping(publish_config.get("topics"))
        self.publish_protocol = str(publish_config.get("protocol", "ipc"))
        self.publish_endpoint = str(
            publish_config.get("endpoint", DEFAULT_PUBLISH_ENDPOINT)
        )
        self.publish_bind = bool(publish_config.get("bind", True))
        self.joystick_topic = str(
            publish_topics.get("joystick_state", DEFAULT_JOYSTICK_TOPIC)
        )
        self.failsafe_topic = str(
            publish_topics.get("failsafe", DEFAULT_FAILSAFE_TOPIC)
        )

        self.subscribe_protocol = str(subscribe_config.get("protocol", "ipc"))
        self.subscribe_endpoint = str(
            subscribe_config.get("endpoint", DEFAULT_SUBSCRIBE_ENDPOINT)
        )
        self.subscribe_bind = bool(subscribe_config.get("bind", False))
        self.subscribe_topics = _string_list(
            subscribe_config.get("topics"),
            [DEFAULT_EXTERNAL_TOPIC],
        )
        self.max_messages_per_tick = max(
            0,
            int(subscribe_config.get("max_messages_per_tick", 50)),
        )
        self.max_queue_size = max(1, int(subscribe_config.get("max_queue_size", 1000)))

        self._context: Any | None = None
        self._pub_socket: Any | None = None
        self._sub_socket: Any | None = None
        self._zmq: Any | None = None
        self._msgpack: Any | None = None
        self._events: deque[AdapterEvent] = deque(maxlen=self.max_queue_size)

    def __enter__(self) -> "ZmqOutputAdapter":
        self._zmq, self._msgpack = _load_dependencies()
        self._context = self._zmq.Context()
        self._pub_socket = self._context.socket(self._zmq.PUB)
        self._sub_socket = self._context.socket(self._zmq.SUB)

        self._open_socket(
            self._pub_socket,
            self.publish_bind,
            _endpoint(self.publish_protocol, self.publish_endpoint),
        )
        subscribe_endpoint = _endpoint(self.subscribe_protocol, self.subscribe_endpoint)
        self._open_socket(self._sub_socket, self.subscribe_bind, subscribe_endpoint)
        for topic in self.subscribe_topics:
            self._sub_socket.setsockopt_string(self._zmq.SUBSCRIBE, topic)
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._pub_socket is not None:
            self._pub_socket.close()
            self._pub_socket = None
        if self._sub_socket is not None:
            self._sub_socket.close()
            self._sub_socket = None
        if self._context is not None:
            self._context.term()
            self._context = None

    def name(self) -> str:
        return "zmq"

    def version(self) -> str:
        return VERSION

    def startup_check(self) -> None:
        if self._pub_socket is None or self._sub_socket is None:
            raise RuntimeError("ZMQ adapter sockets are not open")

    def write_channels(
        self,
        channels: list[int],
        sequence: int,
        timestamp_us: int,
    ) -> None:
        self._publish(
            self.joystick_topic,
            {
                "type": "joystick_state",
                "sequence": sequence,
                "timestamp_us": timestamp_us,
                "channels": list(channels),
            },
        )

    def enter_failsafe(self, reason: str) -> None:
        self._publish(
            self.failsafe_topic,
            {
                "type": "failsafe",
                "active": True,
                "reason": reason,
            },
        )

    def exit_failsafe(self) -> None:
        self._publish(
            self.failsafe_topic,
            {
                "type": "failsafe",
                "active": False,
                "reason": None,
            },
        )

    def tick(self) -> None:
        if self._sub_socket is None or self._zmq is None or self._msgpack is None:
            return

        for _index in range(self.max_messages_per_tick):
            try:
                message = self._sub_socket.recv_multipart(flags=self._zmq.NOBLOCK)
            except self._zmq.Again:
                return
            if len(message) != 2:
                _log("warning", f"zmq adapter dropped malformed multipart message: {message!r}")
                continue
            topic_bytes, payload_bytes = message
            try:
                topic = topic_bytes.decode("utf-8")
                payload = self._msgpack.unpackb(payload_bytes, raw=False)
            except Exception as exc:
                _log("warning", f"zmq adapter dropped malformed inbound message: {exc}")
                continue
            self._events.append(
                AdapterEvent(
                    name="zmq_external",
                    payload={
                        "topic": topic,
                        "payload": payload,
                    },
                )
            )

    def drain_events(self) -> list[AdapterEvent]:
        events = list(self._events)
        self._events.clear()
        return events

    def _publish(self, topic: str, payload: dict[str, object]) -> None:
        if self._pub_socket is None or self._msgpack is None:
            raise RuntimeError("ZMQ adapter publisher is not open")
        self._pub_socket.send_multipart(
            [
                topic.encode("utf-8"),
                self._msgpack.packb(payload, use_bin_type=True),
            ]
        )

    def _open_socket(self, socket: object, bind: bool, endpoint: str) -> None:
        if bind:
            socket.bind(endpoint)  # type: ignore[attr-defined]
        else:
            socket.connect(endpoint)  # type: ignore[attr-defined]


def create_adapter(config: dict[str, object] | None = None) -> ZmqOutputAdapter:
    """Factory used by the local adapter loader."""

    return ZmqOutputAdapter(config)


def _load_dependencies() -> tuple[object, object]:
    try:
        import zmq
        import msgpack
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "ZMQ adapter requires optional dependencies; install bt-joy[zmq]"
        ) from exc
    return zmq, msgpack


def _endpoint(protocol: str, endpoint: str) -> str:
    if "://" in endpoint:
        return endpoint
    return f"{protocol}://{endpoint}"


def _mapping(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return dict(value)
    return {}


def _string_list(value: object, default: list[str]) -> list[str]:
    if value is None:
        return list(default)
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value]
    return list(default)


def _log(level: str, message: str) -> None:
    log_method = getattr(logger, level, None)
    if callable(log_method):
        log_method(message)
