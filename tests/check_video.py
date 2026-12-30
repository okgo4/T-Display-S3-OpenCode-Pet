"""Decode every upstream clip, check JPEG transport limits, and report peak frame size."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from host.library import FILES, Video
from host.transport import MAX_JPEG_BYTES


def check(i):
    video = Video(i, False)
    lengths = []
    try:
        while True:
            frame = video.read()
            if frame is None:
                break
            assert frame.startswith(b"\xff\xd8") and frame.endswith(b"\xff\xd9")
            assert len(frame) <= MAX_JPEG_BYTES, (i, len(frame))
            lengths.append(len(frame))
    finally:
        video.close()
    assert abs(len(lengths) - FILES[i]["frames"]) <= 2, (i, len(lengths), FILES[i]["frames"])
    return len(lengths), max(lengths), sum(lengths) // len(lengths), i


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(check, range(len(FILES))))
    print(
        "Clips:",
        len(results),
        "Frames:",
        sum(r[0] for r in results),
        "Largest JPEG:",
        max(r[1] for r in results),
        "Highest mean:",
        max(r[2] for r in results),
    )
