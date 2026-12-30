"""Include the media partition in a normal PlatformIO firmware upload."""

import sys
from pathlib import Path


def configure_upload(build):
    sys.path.insert(0, str(Path(build.subst("$PROJECT_DIR")) / "tools"))
    try:
        from media_layout import check_media, media_partition
    finally:
        sys.path.pop(0)

    check_media()
    offset, _ = media_partition()
    build.Append(UPLOADERFLAGS=[hex(offset), '"$PROJECT_DIR/.pio/media.bin"'])


Import("env")  # noqa: F821
configure_upload(env)  # noqa: F821
