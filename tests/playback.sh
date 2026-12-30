#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
build=$(mktemp -d .pio/playback.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
(cd "$build" && cc -std=c99 -O2 -c ../../src/vendor/h264bsd/*.c)
g++ -I.pio -std=c++11 -O2 tests/playback.cpp src/player.cpp src/scene.cpp "$build"/*.o -o "$build/player"
"$build/player"
