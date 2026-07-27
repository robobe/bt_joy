"""UDP transport adapter used by the server runtime."""

from __future__ import annotations

import socket

from bt_joy.server.runtime.ports import Address


class UdpPacketTransport:
    """UDP socket adapter used by `bt-joy-server run`."""

    def __init__(self, bind_host: str, bind_port: int, timeout_s: float) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.bind((bind_host, bind_port))
        self._socket.settimeout(timeout_s)

    def receive(self) -> tuple[bytes, Address] | None:
        try:
            payload, address = self._socket.recvfrom(4096)
        except socket.timeout:
            return None
        return payload, address

    def send(self, payload: bytes, address: Address) -> None:
        self._socket.sendto(payload, address)

    def close(self) -> None:
        self._socket.close()
