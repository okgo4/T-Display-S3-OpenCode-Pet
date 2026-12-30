import re
import zlib
from random import Random
from unittest import TestCase
from unittest.mock import patch

from host.library import FILES, INDEX, POOLS, ROOT, Playback, choose


class LibraryTests(TestCase):
    def test_bounds_and_checksums(self):
        self.assertEqual(len(FILES), 110)
        table = (ROOT.parent / "src" / "clips.h").read_text(encoding="utf8")
        checks = re.findall(r"\{(\d+),0x([a-f0-9]+)u,", table)
        self.assertEqual(len(checks), 7)
        for clip in FILES:
            self.assertTrue((ROOT / "webm" / (clip["name"] + ".webm")).is_file())
        for clip, (size, checksum) in zip(FILES[:7], checks[:7]):
            data = (ROOT / "preview" / clip["file"]).read_bytes()
            self.assertLessEqual(len(data), 900000)
            self.assertEqual(len(data), int(size))
            self.assertEqual(zlib.crc32(data), int(checksum, 16))

    def test_state_mapping(self):
        self.assertEqual([INDEX[x] for x in POOLS["events"]["workStatus"]], list(range(1, 7)))
        self.assertEqual(INDEX[POOLS["turn"][0]], 7)

    def test_idle(self):
        rng = Random(0)
        seen = set()
        current = 0
        for _ in range(10000):
            new = choose(current, False, rng=rng)
            if current >= 11:
                self.assertNotEqual(current, new)
            current = new
            seen.add(new)
        expected = {i for i in [0, *range(7, 91)] if FILES[i]["automatic"]}
        self.assertEqual(seen, expected)
        self.assertEqual(len(seen), 66)
        self.assertTrue(seen.isdisjoint({89, 90, 58}))
        text = {INDEX[n] for c in POOLS["categories"] if c.get("noMirror") for n in c["actions"]}
        for _ in range(1000):
            self.assertNotIn(choose(0, True, rng=rng), text)
        self.assertEqual({choose(0, False, True, rng) for _ in range(100)}, set(range(91, 96)))

    def test_empty_pools_fall_back_to_idle(self):
        with patch("host.library.eligible", return_value=[]):
            for click in (True, False):
                self.assertEqual(choose(0, False, click, Random(0)), 0)

    @patch("host.library.Video")
    def test_events_interrupt_manual_playback(self, decoder):
        player = Playback(specific=26)
        player.update("offline", 0)
        decoder.assert_called_with(26, False)
        player.update("working", 0)
        decoder.assert_called_with(2, False)
        player.update("approval", 1)
        decoder.assert_called_with(4, False)
        player.update("done", 1)
        player.update("idle", 1)
        decoder.assert_called_with(5, False)
        player.ended()
        decoder.assert_called_with(26, False)
        player.close()
        self.assertIsNone(player.decoder)
