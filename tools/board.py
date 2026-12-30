"""Optional offline diagnostics and manual playback. Close OpenCode first."""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import NamedTuple

import serial
from serial.tools import list_ports

LOCAL_PROTOCOL = 3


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
            if not status or status.protocol != LOCAL_PROTOCOL or status.streaming:
                raise OSError("Update the display firmware and media partition for local playback")
            return status
        if reply.startswith(b"PLAY ") and len(reply.split()) == 8:
            try:
                status = Status(*map(int, reply.split()[1:]))
            except ValueError:
                continue
    raise OSError("no response from display")


def select_clip(device, index):
    """Explicit --play override only. Normal operation sends state messages exclusively."""
    command = f"SELECT {index}".encode("ascii")
    device.write(command + b"\n")
    end = time.monotonic() + 0.9
    while time.monotonic() < end:
        if device.read_until(b"\n", 96).strip() == b"ACK " + command:
            return
    raise OSError("No clip selection acknowledgement")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="COM5 or /dev/ttyACM0")
    parser.add_argument("--serial", help="Select one USB serial number")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true")
    mode.add_argument("--play", type=int, metavar="NUMBER")
    mode.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    clips = json.loads((root / "assets/catalog.json").read_text(encoding="utf-8"))["files"]
    if args.list:
        for i, clip in enumerate(clips):
            print(i, clip["name"])
        return
    if args.play is not None and not 0 <= args.play < len(clips):
        parser.error("Clip number out of range")
    demo = ("thinking", "working", "result", "approval", "done", "idle", "failed")
    with connect(select_port(args.port, args.serial)) as port:
        start = time.monotonic()
        send_state(port, "idle")
        select_clip(port, -1 if args.demo else args.play)
        try:
            while True:
                state = (
                    demo[int(time.monotonic() - start) // 11 % len(demo)] if args.demo else "idle"
                )
                print(state, send_state(port, state), flush=True)
                time.sleep(1)
        except KeyboardInterrupt:
            select_clip(port, -1)
            send_state(port, "offline")


if __name__ == "__main__":
    main()
