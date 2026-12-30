import unittest
from unittest.mock import Mock, patch

from tools.board import select_clip, select_port, send_state


class BoardTest(unittest.TestCase):
    def test_windows(self):
        a = Mock(vid=0x303A, pid=0x1001, serial_number="A", device="COM5")
        b = Mock(vid=0x303A, pid=0x1001, serial_number="B", device="COM6")
        with patch("tools.board.list_ports.comports", return_value=[a, b]):
            self.assertRaises(OSError, select_port, None, None)
            self.assertEqual(select_port(None, "B"), "COM6")
        with patch("tools.board.sys.platform", "win32"):
            port = Mock()
            port.read_until.side_effect = [b"PLAY 2 12 39 0 3 0 0\n", b"ACK WHALE/1 working WIN\n"]
            self.assertEqual(send_state(port, "working").clip, 2)
            port.write.assert_called_once_with(b"WHALE/1 working WIN\n")

    def test_manual_play(self):
        port = Mock()
        port.read_until.side_effect = [b"WHALE/1 READY\n", b"ACK SELECT 26\n"]
        select_clip(port, 26)
        port.write.assert_called_once_with(b"SELECT 26\n")

    def test_incompatible_firmware(self):
        with patch("tools.board.sys.platform", "linux"):
            port = Mock()
            port.read_until.side_effect = [b"PLAY 0 1 0 0 1 0 0\n", b"ACK WHALE/1 idle LINUX\n"]
            self.assertRaisesRegex(OSError, "firmware", send_state, port, "idle")
