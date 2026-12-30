#pragma once
#include "scene.h"
#include <media.h>
struct plm_video_t;

namespace sea {
class Player {
  plm_video_t *video = nullptr;

public:
  void close();
  bool open(const uint8_t *data, unsigned bytes);
  bool next(uint16_t *frame, bool mirrored);
};

class Schedule {
public:
  Mood state = Idle;
  unsigned index = Idle;
  bool mirror = false;
  int manual = -1;
  bool update(Mood next);
  void tap();
  void ended();
};
} // namespace sea
