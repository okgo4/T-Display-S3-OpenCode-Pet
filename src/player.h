#pragma once
#include "scene.h"
#include "clips.h"
#include <AnimatedGIF.h>

namespace sea {
// Playback of independent, background-disposal GIF frames. Source files
// are never rewritten. The viewport uses one fixed scale for a whole clip.
class Player {
  AnimatedGIF decoder;
  uint16_t *pixels;
  int scale, left, top;
  static void row(GIFDRAW *line);

public:
  int id = -1, shown = 0;
  bool open(int index, uint8_t *data);
  int next(uint16_t *frame);
};
} // namespace sea
