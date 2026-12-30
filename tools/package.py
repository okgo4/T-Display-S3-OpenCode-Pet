"""Build PC and full source bundles from project files, never from a recursive workspace copy."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".pio/build/tdisplay-s3/firmware.bin"
COMMON = """
LICENSE README.md docs/GUIDE.md docs/OFL.txt docs/LICENSE-AnimatedGIF.txt
host/bridge.py host/transport.py host/library.py host/lilygo-whale.js
host/package.json host/start-windows.cmd host/requirements.txt
assets/catalog.json assets/ATTRIBUTION.md assets/LICENSE-dsh-pet.txt
""".split()
SOURCE = """
.gitignore .gitattributes .clang-format ruff.toml platformio.ini
src/main.cpp src/player.cpp src/player.h src/scene.cpp src/scene.h
src/clips.h src/labels.h src/media.S
tools/catalog.py tools/glyphs.py tools/package.py
tests/check_video.py tests/playback.cpp tests/playback.sh
tests/plugin.test.mjs tests/test_bridge.py tests/test_library.py
""".split()


def media():
    catalog = json.loads((ROOT / "assets/catalog.json").read_text(encoding="utf-8"))
    entries = catalog["files"]
    count = len(catalog["animations"]["idle"]) + len(catalog["animations"]["events"]["workStatus"])
    for clip in entries:
        yield f"assets/webm/{clip['name']}.webm"
    for clip in entries[:count]:
        yield f"assets/preview/{clip['file']}"


def package():
    if not BUILD.is_file():
        raise SystemExit("Run 'pio run' before packaging.")
    firmware = BUILD.read_bytes()
    checksum = f"{sha256(firmware).hexdigest()}  whale-app.bin\n"
    common = [*COMMON, *media()]
    with TemporaryDirectory(dir=ROOT) as tmp:
        for name, extra in [("whale-pc.zip", []), ("whale-source.zip", SOURCE)]:
            output = Path(tmp) / name
            with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                for path in common + extra:
                    file = ROOT / path
                    if file.resolve() != file:
                        raise ValueError(f"Expected a regular project file: {path}")
                    archive.write(file, path)
                if extra:
                    archive.writestr("firmware/whale-app.bin", firmware)
                    archive.writestr("firmware/SHA256SUMS", checksum)
            with ZipFile(output) as archive:
                if archive.testzip() is not None:
                    raise ValueError(f"Failed ZIP integrity check: {name}")
            output.replace(ROOT / name)
            print(name)


if __name__ == "__main__":
    package()
