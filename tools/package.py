"""Build PC and full source bundles from project files, never from a recursive workspace copy."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from media_layout import MEDIA, ROOT, check_media, check_pair

BUILD = ROOT / ".pio/build/tdisplay-s3/firmware.bin"
COMMON = """
LICENSE host/README.md
host/lilygo-whale.js
""".split()
SOURCE = """
README.md host/package.json docs/GUIDE.md docs/OFL.txt docs/LICENSE-h264bsd.md docs/Apache-2.0.txt
.gitignore .gitattributes .clang-format ruff.toml platformio.ini partitions.csv
src/main.cpp src/player.cpp src/player.h src/scene.cpp src/scene.h
src/labels.h
assets/catalog.json assets/ATTRIBUTION.md assets/LICENSE-dsh-pet.txt
tools/board.py tools/catalog.py tools/glyphs.py tools/package.py tools/pack_media.py
tools/media_layout.py tools/platformio_media.py tools/requirements.txt
tests/playback.cpp tests/playback.sh
tests/plugin.test.mjs tests/test_board.py tests/test_library.py
""".split()


def decoder():
    for source in sorted((ROOT / "src/vendor/h264bsd").glob("*.[ch]")):
        yield source.relative_to(ROOT).as_posix()


def media():
    catalog = json.loads((ROOT / "assets/catalog.json").read_text(encoding="utf-8"))
    entries = catalog["files"]
    count = len(catalog["animations"]["idle"]) + len(catalog["animations"]["events"]["workStatus"])
    for clip in entries:
        yield f"assets/webm/{clip['name']}.webm"
    for clip in entries[:count]:
        yield f"assets/preview/{clip['file']}"


def package():
    check_media()
    if not BUILD.is_file():
        raise SystemExit("Run 'pio run' before packaging.")
    images = {
        "whale-app.bin": BUILD.read_bytes(),
        "media.bin": MEDIA.read_bytes(),
    }
    check_pair(images["whale-app.bin"], images["media.bin"])
    checksum = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in images.items())
    with TemporaryDirectory(dir=ROOT) as tmp:
        for name, extra in [
            ("whale-pc.zip", []),
            ("whale-source.zip", [*SOURCE, *decoder(), *media()]),
        ]:
            output = Path(tmp) / name
            with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                for path in COMMON + extra:
                    file = ROOT / path
                    if file.resolve() != file:
                        raise ValueError(f"Expected a regular project file: {path}")
                    archive.write(
                        file, "README.md" if not extra and path == "host/README.md" else path
                    )
                if extra:
                    for filename, data in images.items():
                        archive.writestr("firmware/" + filename, data)
                    archive.writestr("firmware/SHA256SUMS", checksum)
            with ZipFile(output) as archive:
                if archive.testzip() is not None:
                    raise ValueError(f"Failed ZIP integrity check: {name}")
            output.replace(ROOT / name)
            print(name)


if __name__ == "__main__":
    package()
