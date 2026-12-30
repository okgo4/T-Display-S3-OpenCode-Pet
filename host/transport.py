"""Serial transport for WHALE/1 commands and JPEG frames."""

import sys
import time
import zlib
from typing import NamedTuple

import serial
from serial.tools import list_ports

MAX_JPEG_BYTES = 16384
VIDEO_PROTOCOL = 2


class Status(NamedTuple):
    clip: int
    frame: int
    displayed: int
    errors: int
    protocol: int
    streaming: int
    clicks: int


def select_port(port, device_id):
    if port:
        return port
    matches = [
        p.device
        for p in list_ports.comports()
        if (p.vid, p.pid) == (0x303A, 0x1001) and (not device_id or p.serial_number == device_id)
    ]
    if len(matches) != 1:
        raise OSError(f"expected one ESP32-S3 USB port, found {len(matches)} (use --port)")
    return matches[0]


def connect(port):
    device = serial.Serial(
        port=None,
        baudrate=115200,
        timeout=0.1,
        write_timeout=0.5,
        exclusive=True if sys.platform.startswith("linux") else None,
    )
    device.dtr = device.rts = False
    device.port = port
    device.open()
    try:
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if device.read_until(b"\n", 96).strip() == b"WHALE/1 READY":
                return device
        raise OSError(f"{port} did not announce WHALE/1")
    except BaseException:
        device.close()
        raise


def send_state(device, state):
    platform = "WIN" if sys.platform == "win32" else "LINUX"
    msg = f"WHALE/1 {state} {platform}"
    device.write((msg + "\n").encode("ascii"))
    status = None
    end = time.monotonic() + 0.9
    while time.monotonic() < end:
        reply = device.read_until(b"\n", 96).strip()
        if reply == ("ACK " + msg).encode():
            if not status or status.protocol != VIDEO_PROTOCOL:
                raise OSError("Update the display firmware for WebM playback")
            return status
        if reply.startswith(b"PLAY ") and len(reply.split()) == 8:
            try:
                status = Status(*map(int, reply.split()[1:]))
            except ValueError:
                continue
    raise OSError("no response from display")


def send_frame(device, clip, number, payload):
    if not 0 < len(payload) <= MAX_JPEG_BYTES:
        raise OSError("Invalid JPEG size for LCD buffer")
    header = f"FRAME {clip} {number} {len(payload)} {zlib.crc32(payload)}\n"
    device.write(header.encode("ascii") + payload)
    deadline = time.monotonic() + 0.8
    while time.monotonic() < deadline:
        reply = device.read_until(b"\n", 96).strip()
        if reply == b"BAD":
            raise OSError("Display rejected JPEG")
        if reply.startswith(b"V "):
            fields = reply.split()
            if len(fields) != 3 or not all(f.isdigit() for f in fields[1:]):
                raise OSError("Malformed frame acknowledgement")
            return int(fields[2])
    raise OSError("Display frame timeout")
