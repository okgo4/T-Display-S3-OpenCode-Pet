"""Shared flash layout and generated-file checks for the build and release tools."""

import csv
import re
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".pio"
MEDIA = OUTPUT / "media.bin"
HEADER = OUTPUT / "media.h"
TABLE = ROOT / "partitions.csv"
# Annex B start code followed by the access unit delimiter emitted by x264.
H264_AUD = b"\x00\x00\x00\x01\x09"


def media_partition():
    with TABLE.open(encoding="utf-8", newline="") as table:
        for row in csv.reader(table, skipinitialspace=True):
            if row and row[0] == "media":
                return int(row[3], 0), int(row[4], 0)
    raise ValueError(f"No media partition in {TABLE}")


def check_media():
    if not MEDIA.is_file() or not HEADER.is_file():
        raise SystemExit("Run python tools/pack_media.py first. See README.md.")
    _, capacity = media_partition()
    if not 0 < MEDIA.stat().st_size <= capacity:
        raise SystemExit("Invalid animation partition size. Run python tools/pack_media.py.")
    with MEDIA.open("rb") as data:
        if data.read(len(H264_AUD)) != H264_AUD:
            raise SystemExit("Expected an H.264 animation pack. Run python tools/pack_media.py.")
    inputs = [
        ROOT / "assets/catalog.json",
        ROOT / "tools/pack_media.py",
        TABLE,
        MEDIA,
        *ROOT.glob("assets/webm/*.webm"),
    ]
    built = HEADER.stat().st_mtime_ns
    if any(path.stat().st_mtime_ns > built for path in inputs):
        raise SystemExit("Media changed. Rebuild with python tools/pack_media.py.")


def check_pair(firmware, data):
    """Compare the flash image with the exact little-endian Clip table linked into the app."""
    entries = re.findall(
        r"{(\d+), (\d+), 0x([a-f0-9]+), (\d+)}", HEADER.read_text(encoding="utf-8")
    )
    table = bytearray()
    cursor = 0
    for start, size, crc, frames in entries:
        offset, length, checksum = int(start), int(size), int(crc, 16)
        end = offset + length
        if (
            offset != cursor
            or end > len(data)
            or not data.startswith(H264_AUD, offset, end)
            or zlib.crc32(data[offset:end]) != checksum
        ):
            raise ValueError("Animation data does not match media.h. Rebuild the media partition.")
        table.extend(struct.pack("<4I", offset, length, checksum, int(frames)))
        cursor = (end + 3) & ~3
    if not table or cursor != len(data) or table not in firmware:
        raise ValueError("Firmware and media index differ. Rebuild the firmware with pio run.")
