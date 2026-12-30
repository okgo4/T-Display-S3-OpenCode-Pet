#include "player.h"
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <algorithm>
#define PL_MPEG_IMPLEMENTATION
#define PLM_NO_STDIO
#include "vendor/pl_mpeg.h"

namespace sea {
void Player::close() {
  if (video)
    plm_video_destroy(video);
  video = nullptr;
}

bool Player::open(const uint8_t *data, unsigned bytes) {
  close();
  // PLM's fixed input buffer only reads the memory-mapped flash and never owns it.
  auto buffer = plm_buffer_create_with_memory(const_cast<uint8_t *>(data), bytes, 0);
  video = plm_video_create_with_buffer(buffer, 1);
  plm_video_set_no_delay(video, 1);
  return plm_video_get_width(video) == panelWidth && plm_video_get_height(video) == height;
}

static int channel(int x) { return x < 0 ? 0 : x > 255 ? 255 : x; }

bool Player::next(uint16_t *frame, bool mirrored) {
  auto f = video ? plm_video_decode(video) : nullptr;
  if (!f)
    return false;
  // BT.601 limited-range YCbCr 4:2:0 to RGB565, skipping MPEG block padding.
  for (int y = 0; y < height; y++) {
    const auto *luma = f->y.data + y * f->y.width;
    const int row = (y / 2) * f->cb.width;
    auto out = frame + y * panelWidth;
    for (int x = 0; x < panelWidth; x += 2) {
      const int u = f->cb.data[row + x / 2] - 128, v = f->cr.data[row + x / 2] - 128;
      for (int k = x; k < x + 2; k++) {
        const int l = 298 * (luma[k] - 16) + 128;
        int r = channel((l + 409 * v) >> 8), g = channel((l - 100 * u - 208 * v) >> 8),
            b = channel((l + 516 * u) >> 8);
        out[mirrored ? panelWidth - 1 - k : k] = ((r & 248) << 8) | ((g & 252) << 3) | (b >> 3);
      }
    }
  }
  return true;
}

static unsigned pick(const uint8_t *items, unsigned count, unsigned previous) {
  if (count <= 1)
    return items[0];
  unsigned pos = rand() % count;
  if (items[pos] == previous)
    pos = (pos + 1 + rand() % (count - 1)) % count;
  return items[pos];
}

static unsigned randomIdle(unsigned previous, bool mirror) {
  using namespace media;
  int roll = rand() % 100;
  if (roll < idleWeight)
    return Idle;
  if ((roll -= idleWeight) < turnWeight)
    return pick(turns, sizeof(turns), previous);
  if ((roll -= turnWeight) < moveWeight)
    return pick(moves, sizeof(moves), previous);
  int total = 0;
  for (auto &g : groups)
    if (!mirror || !g.noMirror)
      total += g.weight;
  if (!total)
    return Idle;
  roll = rand() % total;
  for (auto &g : groups) {
    if (mirror && g.noMirror)
      continue;
    if (roll < int(g.weight))
      return pick(g.ids, g.count, previous);
    roll -= g.weight;
  }
  return Idle;
}

bool Schedule::update(Mood next) {
  if (next == state)
    return false;
  state = next;
  if (state == Idle)
    return false; // Let the last work clip finish.
  index = state;
  mirror = false;
  return true;
}

void Schedule::tap() {
  if (state == Idle)
    index = pick(media::clicks, sizeof(media::clicks), index);
}

void Schedule::ended() {
  if (state != Idle && state != Done && state != Failed) {
    index = state;
    return;
  }
  if (manual >= 0) {
    index = manual;
    mirror = false;
    return;
  }
  for (auto id : media::clicks)
    if (index == id) {
      index = Idle;
      return;
    }
  if (index > Idle && index < MoodCount) {
    index = Idle;
    return;
  }
  for (auto id : media::turns)
    if (index == id)
      mirror = !mirror;
  index = randomIdle(index, mirror);
}
} // namespace sea
