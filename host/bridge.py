"""Forward OpenCode state to one local T-Display-S3. Python 3.9+."""

import argparse
import json
import os
import shutil
import signal
import socket
import sys
import time
import uuid
from pathlib import Path

if __package__:
    from .library import FILES, Playback
    from .transport import connect, select_port, send_state
else:
    from library import FILES, Playback
    from transport import connect, select_port, send_state

ORDER = ("idle", "result", "thinking", "working", "done", "failed", "approval")
PORT = 43713
HEARTBEAT_TTL = 5
TERMINAL_SECONDS = 5
DEMO = ("thinking", "working", "result", "approval", "done", "idle", "failed")


class Sources:
    """Each OpenCode workspace sends a heartbeat. Expire crashed clients."""

    def __init__(self):
        self.peers = {}

    def accept(self, packet, now):
        try:
            msg = json.loads(packet)
            if not isinstance(msg, dict) or msg.get("v") != 1 or msg.get("state") not in ORDER:
                return
            source = str(uuid.UUID(str(msg["source"])))
        except (KeyError, ValueError, RecursionError):
            return
        state = msg["state"]
        if source not in self.peers and len(self.peers) >= 256:
            return
        # A short-lived CLI may exit immediately after sending "done".
        previous = self.peers.get(source)
        expires = now + HEARTBEAT_TTL
        done_until = 0
        if state in ("done", "failed"):
            done_until = (
                previous[2] if previous and previous[0] == state else now + TERMINAL_SECONDS
            )
            expires = max(expires, done_until)
        self.peers[source] = (state, expires, done_until)

    def current(self, now):
        self.peers = {key: pair for key, pair in self.peers.items() if pair[1] > now}
        states = (
            "idle" if s in ("done", "failed") and now >= end else s
            for s, _, end in self.peers.values()
        )
        return max(states, key=ORDER.index, default="offline")


def receive_events(listener, sources, timeout):
    listener.settimeout(timeout)
    try:
        packet = listener.recv(512)
    except (socket.timeout, BlockingIOError):
        return
    sources.accept(packet, time.monotonic())


def serve(device, listener, sources, args):
    playback = Playback(args.play, args.verbose)
    start = time.monotonic()
    last = None
    refresh = 0
    try:
        while True:
            timeout = min(0.08, max(0, playback.due - time.monotonic()))
            receive_events(listener, sources, timeout)
            now = time.monotonic()
            state = sources.current(now)
            if args.demo:
                state = DEMO[int(now - start) // 11 % len(DEMO)]
            if state != last or now >= refresh:
                status = send_state(device, state)
                if args.verbose:
                    print("PLAY", status, flush=True)
                playback.update(state, status.clicks)
                if state != last:
                    print(f"ACK {state}", flush=True)
                last, refresh = state, now + 0.7
            playback.step(device)
    finally:
        playback.close()


def run(args):
    sources = Sources()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.bind(("127.0.0.1", PORT))
        error = None
        while True:
            try:
                with connect(select_port(args.port, args.serial)) as device:
                    print(f"Connected to {device.port}", flush=True)
                    error = None
                    serve(device, listener, sources, args)
            except OSError as exc:
                if str(exc) != error:
                    error = str(exc)
                    print(error, file=sys.stderr, flush=True)
                # Keep consuming heartbeats while waiting to reconnect.
                retry = time.monotonic() + 2
                while time.monotonic() < retry:
                    receive_events(listener, sources, 0.1)
                    sources.current(time.monotonic())


def install_plugin():
    root = Path(
        os.getenv("OPENCODE_CONFIG_DIR")
        or Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
    )
    target = root / "plugins" / "lilygo-whale.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).with_name(target.name)
    if target.exists():
        if target.read_bytes() != source.read_bytes():
            raise SystemExit(f"Refusing to overwrite a different file: {target}")
        print(f"Plugin already installed: {target}")
        return
    shutil.copyfile(source, target)
    print(f"Installed {target}. Restart OpenCode to activate.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="e.g. COM4 or /dev/ttyACM0")
    parser.add_argument("--serial", help="USB serial number for auto detection")
    parser.add_argument("--install", action="store_true", help="install plugin, then exit")
    parser.add_argument("--demo", action="store_true", help="cycle through the OpenCode states")
    parser.add_argument("--verbose", action="store_true", help="show playback counters")
    parser.add_argument("--list", action="store_true", help="list available video clips")
    parser.add_argument("--play", type=int, help="play this file number when idle")
    options = parser.parse_args()
    if sys.platform.startswith("linux"):
        signal.signal(signal.SIGTERM, signal.default_int_handler)
    if options.play is not None and not 0 <= options.play < len(FILES):
        parser.error("file number out of range")
    try:
        if options.list:
            for index, entry in enumerate(FILES):
                print(index, entry["name"])
        elif options.install:
            install_plugin()
        else:
            run(options)
    except KeyboardInterrupt:
        pass
