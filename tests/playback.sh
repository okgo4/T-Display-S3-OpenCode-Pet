#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
lib=.pio/libdeps/tdisplay-s3/AnimatedGIF/src
g++ -D__LINUX__ -DreadFLASH=readMem -I"$lib" -std=c++11 -O2 tests/playback.cpp src/player.cpp src/scene.cpp "$lib"/AnimatedGIF.cpp -o .pio/test-player
python3 - <<'PY'
import subprocess,json
from pathlib import Path
files=json.loads(Path('assets/catalog.json').read_text(encoding='utf8'))['files']
subprocess.run(['.pio/test-player',*['assets/preview/'+f['file'] for f in files[:7]]],check=True)
PY
