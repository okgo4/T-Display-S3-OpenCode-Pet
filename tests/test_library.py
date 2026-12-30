import json
import re
import zlib
from unittest import TestCase

from tools.media_layout import HEADER, MEDIA, ROOT, check_pair, media_partition

CATALOG = json.loads((ROOT / "assets/catalog.json").read_text(encoding="utf8"))


class LibraryTests(TestCase):
    def test_media_partition(self):
        data = MEDIA.read_bytes()
        header = HEADER.read_text(encoding="utf8")
        entries = re.findall(r"{(\d+), (\d+), 0x([a-f0-9]+), (\d+)}", header)
        self.assertEqual(len(entries), len(CATALOG["files"]))
        _, capacity = media_partition()
        self.assertLessEqual(len(data), capacity)
        previous = 0
        for entry, source in zip(entries, CATALOG["files"]):
            start, size, crc, frames = entry
            start, size = int(start), int(size)
            self.assertEqual(start, previous)
            clip = data[start : start + size]
            self.assertEqual(len(clip), size)
            self.assertEqual(zlib.crc32(clip), int(crc, 16))
            self.assertEqual(clip.count(b"\x00\x00\x00\x01\x09"), int(frames))
            self.assertLessEqual(abs(int(frames) - source["frames"]), 2)
            previous = (start + size + 3) & ~3
        self.assertEqual(previous, len(data))

    def test_sources(self):
        clips = CATALOG["files"]
        self.assertEqual(len(clips), 110)
        for item in clips:
            self.assertTrue((ROOT / "assets/webm" / (item["name"] + ".webm")).is_file())
        pools = CATALOG["animations"]
        self.assertEqual(
            pools["idle"] + pools["events"]["workStatus"], [c["name"] for c in clips[:7]]
        )

    def test_package_rejects_mismatched_images(self):
        firmware = (ROOT / ".pio/build/tdisplay-s3/firmware.bin").read_bytes()
        data = bytearray(MEDIA.read_bytes())
        check_pair(firmware, data)
        with self.assertRaisesRegex(ValueError, "Firmware"):
            check_pair(b"unrelated build", data)
        data[-8] ^= 1
        with self.assertRaisesRegex(ValueError, "Animation data"):
            check_pair(firmware, data)
