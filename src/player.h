#pragma once
#include "scene.h"
#include <media.h>
struct storage;

namespace sea {
class Player {
  storage *video = nullptr;
  uint8_t *buffer = nullptr, *cursor = nullptr;
  unsigned remaining = 0;
  const uint8_t *decode();
  bool haveHistory = false;
  uint8_t luma[panelPixels], cb[panelPixels / 4], cr[panelPixels / 4];

public:
  Player() = default;
  Player(const Player &) = delete;
  Player &operator=(const Player &) = delete;

  ~Player() { close(); }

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
