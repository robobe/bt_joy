import unittest

import bt_joy.protocol as legacy_protocol
from bt_joy.udp import protocol as udp_protocol


class UdpProtocolCompatTest(unittest.TestCase):
    def test_legacy_protocol_imports_new_udp_protocol_functions(self) -> None:
        frame = legacy_protocol.pack_frame([1000, 1500], sequence=1, timestamp=2)

        self.assertEqual(udp_protocol.unpack_frame(frame), (1, 2, [1000, 1500]))


if __name__ == "__main__":
    unittest.main()
