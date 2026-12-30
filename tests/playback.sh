#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
g++ -I.pio -std=c++11 -O2 tests/playback.cpp src/player.cpp src/scene.cpp -o .pio/test-player
.pio/test-player
