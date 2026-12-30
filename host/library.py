"""Real-time playback of the original transparent VP9 files on the USB LCD."""

import json
import random
import subprocess
import time
from pathlib import Path

import imageio_ffmpeg

if __package__:
    from .transport import send_frame
else:
    from transport import send_frame

ROOT = Path(__file__).resolve().parent.parent / "assets"
CONFIG = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
FILES = CONFIG["files"]
INDEX = {entry["name"]: number for number, entry in enumerate(FILES)}
POOLS = CONFIG["animations"]
WEIGHTS = CONFIG["animationWeights"]
STATES = ("idle", "thinking", "working", "result", "approval", "done", "failed")
FPS = 12
TURN_IDS = {INDEX[name] for name in POOLS["turn"]}
EVENT_IDS = {INDEX[name] for name in POOLS["events"]["workStatus"] + POOLS["clicks"]}


def eligible(pool):
    return [name for name in pool if FILES[INDEX[name]]["automatic"]]


def choose(current, mirrored, clicked=False, rng=random):
    if clicked:
        pool = POOLS["clicks"]
    else:
        roll = rng.random() * 100
        if roll < WEIGHTS["idle"]:
            pool = POOLS["idle"]
        elif roll < WEIGHTS["idle"] + WEIGHTS["turn"]:
            pool = POOLS["turn"]
        elif roll < sum(WEIGHTS.values()):
            pool = [item["name"] for item in POOLS["moves"]["actions"]]
        else:
            cats = [
                c
                for c in POOLS["categories"]
                if eligible(c["actions"]) and not (mirrored and c.get("noMirror"))
            ]
            if not cats:
                return 0
            pool = rng.choices(cats, weights=[c["weight"] for c in cats])[0]["actions"]
    choices = [INDEX[s] for s in eligible(pool)]
    return rng.choice([i for i in choices if i != current] or choices or [0])


def viewport(index, mirrored):
    # Convert the union of all non-empty frame rectangles to VP9 coordinates.
    # A fixed viewport avoids zoom changes as the character moves.
    left, top, right, bottom = FILES[index]["bounds"]
    x = max(0, left * 320 // 220 * 2 - 4)
    y = max(0, top * 180 // 124 * 2 - 4)
    w = min(640, (right * 320 + 219) // 220 * 2 + 4) - x
    h = min(360, (bottom * 180 + 123) // 124 * 2 + 4) - y
    ratio = min(158 / w, 168 / h)
    dw = round(w * ratio / 2) * 2
    dh = round(h * ratio / 2) * 2
    flip = ",hflip" if mirrored else ""
    return (
        f"color=c=0x101831:s=160x170:r={FPS}[bg];"
        f"[0:v]fps={FPS},crop={w}:{h}:{x}:{y},scale={dw}:{dh}:flags=lanczos,"
        f"setsar=1{flip}[fg];[bg][fg]overlay=x=(W-w)/2:y=H-h-2:shortest=1,"
        "format=yuvj420p"
    )


class Video:
    """Bounded streaming decoder. Only the frame being shown crosses USB."""

    def __init__(self, index, mirrored):
        path = ROOT / "webm" / (FILES[index]["name"] + ".webm")
        self.process = subprocess.Popen(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-nostdin",
                "-loglevel",
                "error",
                "-threads",
                "2",
                "-c:v",
                "libvpx-vp9",
                "-i",
                str(path),
                "-an",
                "-filter_complex_threads",
                "1",
                "-filter_complex",
                viewport(index, mirrored),
                "-threads",
                "1",
                "-c:v",
                "mjpeg",
                "-q:v",
                "3",
                "-f",
                "image2pipe",
                "pipe:1",
            ],
            stdout=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.buffer = bytearray()
        self.frames = 0

    def read(self):
        while True:
            end = self.buffer.find(b"\xff\xd9")
            if end >= 0:
                frame = bytes(self.buffer[: end + 2])
                del self.buffer[: end + 2]
                self.frames += 1
                return frame
            block = self.process.stdout.read1(16384)
            if not block:
                if not self.frames or self.process.wait() != 0:
                    raise OSError("Could not decode WebM video")
                return None
            self.buffer.extend(block)
            if len(self.buffer) > 65536:
                raise OSError("Invalid frame in video stream")

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.stdout.close()
        self.process.wait()


class Playback:
    def __init__(self, specific=None, verbose=False):
        self.specific, self.verbose = specific, verbose
        self.decoder = None
        self.index = 0
        self.state = None
        self.mirror = False
        self.clicks = None
        self.due = 0

    def close(self):
        if self.decoder:
            self.decoder.close()
            self.decoder = None

    def start(self, index):
        self.close()
        self.index = index
        self.decoder = Video(index, self.mirror)
        self.due = 0
        if self.verbose:
            print("Video", index, FILES[index]["name"], flush=True)

    def update(self, raw, clicks):
        state = "idle" if raw == "offline" else raw
        tap = self.clicks is not None and self.clicks != clicks
        self.clicks = clicks
        if state != self.state:
            self.state = state
            if state != "idle":
                self.mirror = False
                self.start(STATES.index(state))
            elif self.decoder is None:
                self.start(self.specific if self.specific is not None else 0)
            # Clearing a work event lets the current clip finish once.
        if tap and state == "idle":
            self.start(choose(self.index, self.mirror, clicked=True))

    def ended(self):
        if self.state not in ("idle", "done", "failed"):
            self.start(STATES.index(self.state))
        elif self.specific is not None:
            self.start(self.specific)
        elif self.index in EVENT_IDS:
            self.start(0)
        else:
            if self.index in TURN_IDS:
                self.mirror = not self.mirror
            self.start(choose(self.index, self.mirror))

    def step(self, device):
        if not self.decoder or time.monotonic() < self.due:
            return
        # Drop late frames on a slower USB port rather than slowing the clip.
        while True:
            payload = self.decoder.read()
            if payload is None:
                self.ended()
                return
            now = time.monotonic()
            if not self.due:
                self.due = now
            self.due += 1 / FPS
            if self.due > now:
                break
        clicks = send_frame(device, self.index, self.decoder.frames, payload)
        self.update(self.state, clicks)
