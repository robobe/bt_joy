import unittest

from bt_joy.udp.transport import UdpTransport


class UdpTransportTest(unittest.TestCase):
    def test_send_before_open_raises_runtime_error(self) -> None:
        transport = UdpTransport("127.0.0.1", 9000)

        with self.assertRaisesRegex(RuntimeError, "UdpTransport is not open"):
            transport.send(b"packet")

    def test_receive_before_open_raises_runtime_error(self) -> None:
        transport = UdpTransport("127.0.0.1", 9000)

        with self.assertRaisesRegex(RuntimeError, "UdpTransport is not open"):
            transport.receive_available()


if __name__ == "__main__":
    unittest.main()
