import json
import unittest
import uuid
from unittest.mock import Mock, patch

from host.bridge import Sources
from host.transport import select_port, send_frame, send_state


def packet(state, peer=1):
    return json.dumps({"v": 1, "source": str(uuid.UUID(int=peer)), "state": state}).encode()


class BridgeTest(unittest.TestCase):
    def test_priority_and_expiration(self):
        sources = Sources()
        for index, state in enumerate(["approval", "working", "done", "idle"]):
            sources.accept(packet(state, index), index)
        self.assertEqual(sources.current(4), "approval")
        self.assertEqual(sources.current(5), "done")
        self.assertEqual(sources.current(7), "idle")
        self.assertEqual(sources.current(12), "offline")

    def test_done_does_not_flicker(self):
        sources = Sources()
        for t in (0, 2, 4):
            sources.accept(packet("done"), t)
        self.assertEqual(sources.current(4), "done")
        self.assertEqual(sources.current(5), "idle")
        self.assertEqual(sources.current(9), "offline")

    def test_bad_packets(self):
        sources = Sources()
        for data in [b"[]", b"no", b"{}", packet("invalid"), b'{"v":1,"state":"idle"}']:
            sources.accept(data, 0)
        self.assertEqual(sources.current(0), "offline")

    def test_windows(self):
        a = Mock(vid=0x303A, pid=0x1001, serial_number="A", device="COM5")
        b = Mock(vid=0x303A, pid=0x1001, serial_number="B", device="COM6")
        with patch("host.transport.list_ports.comports", return_value=[a, b]):
            self.assertRaises(OSError, select_port, None, None)
            self.assertEqual(select_port(None, "B"), "COM6")
        with patch("host.transport.sys.platform", "win32"):
            port = Mock()
            port.read_until.side_effect = [b"PLAY 2 12 39 0 2 1 0\n", b"ACK WHALE/1 working WIN\n"]
            self.assertEqual(send_state(port, "working").clip, 2)
            port.write.assert_called_once_with(b"WHALE/1 working WIN\n")

    def test_frame_transfer(self):
        port = Mock()
        port.read_until.side_effect = [b"WHALE/1 READY\n", b"V 22 3\n"]
        self.assertEqual(send_frame(port, 11, 24, b"abc"), 3)
        port.write.assert_called_once_with(b"FRAME 11 24 3 891568578\nabc")

    def test_invalid_reply(self):
        for reply in (b"BAD", b"V 42", b"V 42 NaN"):
            port = Mock()
            port.read_until.return_value = reply
            self.assertRaises(OSError, send_frame, port, 1, 9, b"abc")

    def test_size_limit_checked_before_write(self):
        port = Mock()
        for payload in (b"", bytes(16385)):
            self.assertRaises(OSError, send_frame, port, 1, 1, payload)
        port.write.assert_not_called()

    def test_incompatible_firmware(self):
        with patch("host.transport.sys.platform", "linux"):
            port = Mock()
            port.read_until.side_effect = [b"PLAY 0 1 0 0 1 0 0\n", b"ACK WHALE/1 idle LINUX\n"]
            self.assertRaisesRegex(OSError, "firmware", send_state, port, "idle")
