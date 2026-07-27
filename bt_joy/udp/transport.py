"""Nonblocking UDP transport adapter for runtime packets."""

from __future__ import annotations

from dataclasses import dataclass
import socket


@dataclass(frozen=True)
class UdpPacket:
    payload: bytes
    address: tuple[str, int]


class UdpTransport:
    """Send and receive UDP packets without blocking the runtime loop."""

    def __init__(self, host: str, port: int) -> None:
        self.address = (host, port)
        self._socket: socket.socket | None = None

    def __enter__(self) -> "UdpTransport":
        self.open()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def open(self) -> None:
        if self._socket is not None:
            return
        udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_socket.setblocking(False)
        self._socket = udp_socket

    def close(self) -> None:
        if self._socket is None:
            return
        udp_socket = self._socket
        self._socket = None
        try:
            udp_socket.close()
        except OSError:
            pass

    def send(self, packet: bytes) -> None:
        self._require_socket().sendto(packet, self.address)

    def receive_available(self) -> list[UdpPacket]:
        udp_socket = self._require_socket()
        packets: list[UdpPacket] = []
        while True:
            try:
                payload, address = udp_socket.recvfrom(65535)
            except BlockingIOError:
                return packets
            packets.append(UdpPacket(payload=payload, address=address))

    def _require_socket(self) -> socket.socket:
        if self._socket is None:
            raise RuntimeError("UdpTransport is not open")
        return self._socket
