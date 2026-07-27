#!/usr/bin/env python3
"""Standalone ZMQ peer for the bt-joy server ZMQ adapter."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any


DEFAULT_SERVER_PUB_ENDPOINT = "ipc:///tmp/bt_joy_server_pub.ipc"
DEFAULT_EXTERNAL_PUB_ENDPOINT = "ipc:///tmp/bt_joy_external_pub.ipc"
DEFAULT_SUBSCRIBE_TOPICS = ("joystick.state", "joystick.failsafe")
DEFAULT_PUBLISH_TOPIC = "bt_joy.external"
DEFAULT_PUBLISH_RATE_HZ = 1.0
DEFAULT_MESSAGE = "hello from zmq mock"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Subscribe to bt-joy ZMQ adapter telemetry and publish mock external events.",
    )
    parser.add_argument(
        "--server-pub-endpoint",
        default=DEFAULT_SERVER_PUB_ENDPOINT,
        help="ZMQ endpoint published by the bt-joy server adapter.",
    )
    parser.add_argument(
        "--external-pub-endpoint",
        default=DEFAULT_EXTERNAL_PUB_ENDPOINT,
        help="ZMQ endpoint for mock external events consumed by the bt-joy server adapter.",
    )
    parser.add_argument(
        "--subscribe-topic",
        action="append",
        dest="subscribe_topics",
        default=None,
        help="Telemetry topic to subscribe to. May be provided more than once.",
    )
    parser.add_argument(
        "--publish-topic",
        default=DEFAULT_PUBLISH_TOPIC,
        help="Topic used for generated external events.",
    )
    parser.add_argument(
        "--publish-rate-hz",
        type=float,
        default=DEFAULT_PUBLISH_RATE_HZ,
        help="Generated external event publish rate.",
    )
    return parser.parse_args(argv)


def make_external_event(sequence: int, timestamp_us: int) -> dict[str, object]:
    return {
        "type": "mock_external_event",
        "sequence": sequence,
        "timestamp_us": timestamp_us,
        "message": DEFAULT_MESSAGE,
    }


def encode_payload(msgpack_module: object, payload: dict[str, object]) -> bytes:
    return msgpack_module.packb(payload, use_bin_type=True)  # type: ignore[attr-defined]


def decode_payload(msgpack_module: object, payload: bytes) -> Any:
    return msgpack_module.unpackb(payload, raw=False)  # type: ignore[attr-defined]


def now_us() -> int:
    return time.time_ns() // 1000


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    subscribe_topics = tuple(args.subscribe_topics or DEFAULT_SUBSCRIBE_TOPICS)
    publish_period_s = 1.0 / args.publish_rate_hz if args.publish_rate_hz > 0 else 0.0

    try:
        import msgpack
        import zmq
    except ModuleNotFoundError as exc:
        print(
            f"missing optional dependency {exc.name!r}; install with: "
            'pip install -e "bt_joy[zmq]"',
            file=sys.stderr,
        )
        return 2

    context = zmq.Context()
    sub_socket = context.socket(zmq.SUB)
    pub_socket = context.socket(zmq.PUB)
    sequence = 0
    next_publish_at = time.monotonic()

    try:
        sub_socket.connect(args.server_pub_endpoint)
        for topic in subscribe_topics:
            sub_socket.setsockopt_string(zmq.SUBSCRIBE, topic)

        pub_socket.bind(args.external_pub_endpoint)
        print(f"subscribed {args.server_pub_endpoint} topics={','.join(subscribe_topics)}")
        print(f"publishing {args.external_pub_endpoint} topic={args.publish_topic}")

        while True:
            while True:
                try:
                    topic_bytes, payload_bytes = sub_socket.recv_multipart(flags=zmq.NOBLOCK)
                except zmq.Again:
                    break
                topic = topic_bytes.decode("utf-8")
                payload = decode_payload(msgpack, payload_bytes)
                print(f"{topic} {json.dumps(payload, sort_keys=True)}")

            current_time = time.monotonic()
            if current_time >= next_publish_at:
                event = make_external_event(sequence, now_us())
                pub_socket.send_multipart(
                    [
                        args.publish_topic.encode("utf-8"),
                        encode_payload(msgpack, event),
                    ]
                )
                print(f"{args.publish_topic} {json.dumps(event, sort_keys=True)}")
                sequence += 1
                next_publish_at = current_time + publish_period_s

            time.sleep(0.02)
    except KeyboardInterrupt:
        return 0
    finally:
        sub_socket.close()
        pub_socket.close()
        context.term()


if __name__ == "__main__":
    raise SystemExit(main())
