"""Prepare the T-Display-S3 flash partition from the project's existing video files."""

import json
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor

import imageio_ffmpeg
from media_layout import HEADER, MEDIA, OUTPUT, ROOT, media_partition

CONFIG = json.loads((ROOT / "assets/catalog.json").read_text(encoding="utf-8"))
FILES = CONFIG["files"]
POOLS = CONFIG["animations"]
INDEX = {f["name"]: i for i, f in enumerate(FILES)}
STATES = POOLS["idle"] + POOLS["events"]["workStatus"]
AUTO_ACTIONS = {
    *POOLS["turn"],
    *POOLS["clicks"],
    *(action["name"] for action in POOLS["moves"]["actions"]),
    *(name for category in POOLS["categories"] for name in category["actions"]),
}
_, CAPACITY = media_partition()
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FPS = 12


def viewport(index):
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
    return (
        f"color=c=0x101831:s=160x170:r={FPS}[bg];"
        f"[0:v]fps={FPS},crop={w}:{h}:{x}:{y},scale={dw}:{dh}:flags=lanczos,"
        "setsar=1[fg];[bg][fg]overlay=x=(W-w)/2:y=H-h-2:shortest=1,"
        "format=yuv420p,settb=1/24,setpts=N"
    )


def encode(index):
    # MPEG-1 requires a standard frame rate. Store ticks at 24, present at 12 fps.
    clip = FILES[index]
    path = ROOT / "assets/webm" / (clip["name"] + ".webm")
    # Lower quantizers preserve detail. Give priority to the seven status clips.
    if clip["name"] in STATES:
        quality = 3
    elif clip["automatic"] and clip["name"] in AUTO_ACTIONS:
        quality = 7
    else:
        quality = 8
    return subprocess.check_output(
        [
            FFMPEG,
            "-nostdin",
            "-loglevel",
            "error",
            "-threads",
            "1",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(path),
            "-an",
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            viewport(index),
            "-threads",
            "1",
            "-c:v",
            "mpeg1video",
            "-r",
            "24",
            "-fps_mode",
            "cfr",
            "-mbd",
            "rd",
            "-trellis",
            "2",
            "-mpv_flags",
            "+mv0",
            "-q:v",
            str(quality),
            "-g",
            "120",
            "-bf",
            "0",
            "-f",
            "mpeg1video",
            "pipe:1",
        ]
    )


def playlist(lines):
    def pool(key, names):
        ids = [str(INDEX[n]) for n in names if FILES[INDEX[n]]["automatic"]]
        lines.append(f"constexpr uint8_t {key}[] = {{{','.join(ids) or '0'}}};")
        return len(ids)

    pool("turns", POOLS["turn"])
    pool("moves", [a["name"] for a in POOLS["moves"]["actions"]])
    pool("clicks", POOLS["clicks"])
    groups = []
    for i, cat in enumerate(POOLS["categories"]):
        key = f"group{i}"
        count = pool(key, cat["actions"])
        if count:
            mirror = str(bool(cat.get("noMirror"))).lower()
            groups.append(f"  {{{key}, {count}, {cat['weight']}, {mirror}}},")
    lines.extend(
        [
            "struct Group { const uint8_t *ids; unsigned count, weight; bool noMirror; };",
            "constexpr Group groups[] = {",
            *groups,
            "};",
        ]
    )
    for key, w in CONFIG["animationWeights"].items():
        lines.append(f"constexpr int {key}Weight = {w};")


def main():
    if len(INDEX) != len(FILES) or len(FILES) > 256:
        raise ValueError("Clip names must be unique and IDs must fit in one byte")
    if STATES != [clip["name"] for clip in FILES[:7]]:
        raise ValueError("The first seven clips must match the firmware state order")
    lines = [
        "#pragma once",
        "#include <stdint.h>",
        "namespace media {",
        "struct Clip { uint32_t offset,size,crc,frames; };",
        "constexpr Clip clips[] = {",
    ]
    output = bytearray()
    total = 0
    with ThreadPoolExecutor(4) as pool:
        for i, data in enumerate(pool.map(encode, range(len(FILES)))):
            frames = data.count(b"\0\0\1\0")
            if abs(frames - FILES[i]["frames"]) > 2 or not data.startswith(b"\0\0\1\xb3"):
                raise ValueError((i, frames, FILES[i]["frames"]))
            total += frames
            lines.append(f"  {{{len(output)}, {len(data)}, 0x{zlib.crc32(data):08x}, {frames}}},")
            output.extend(data)
            output.extend(bytes(-len(output) % 4))
    lines += [
        "};",
        "constexpr unsigned count=sizeof(clips)/sizeof(clips[0]);",
        f"constexpr int fps={FPS};",
    ]
    playlist(lines)
    lines.append("}")
    print(f"{len(FILES)} clips, {total} frames, {len(output)}/{CAPACITY} bytes")
    if len(output) > CAPACITY:
        raise ValueError("Media does not fit in the flash partition")
    OUTPUT.mkdir(exist_ok=True)
    MEDIA.write_bytes(output)
    HEADER.write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
