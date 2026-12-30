#include "player.h"
#include <cstdlib>
#include <cstring>
#include <algorithm>
extern "C" {
#include "vendor/h264bsd/h264bsd_decoder.h"
}

namespace sea {
namespace {
constexpr int halfWidth = panelWidth / 2, halfHeight = height / 2;
constexpr int codedHeight = (height + 15) & ~15;
constexpr int planeSize = panelWidth * codedHeight;
static_assert(panelWidth % 16 == 0 && height % 2 == 0, "Expected unpadded rows and even height");
} // namespace

void Player::close() {
  if (video) {
    h264bsdShutdown(video);
    h264bsdFree(video);
    video = nullptr;
  }
  free(buffer);
  buffer = cursor = nullptr;
  remaining = 0;
  haveHistory = false;
}

bool Player::open(const uint8_t *data, unsigned bytes) {
  close();
  if (!data || !bytes)
    return false;
  // h264bsd removes emulation-prevention bytes in place. Keep flash read-only.
  buffer = static_cast<uint8_t *>(malloc(bytes));
  if (!buffer)
    return false;
  video = h264bsdAlloc();
  if (!video || h264bsdInit(video, 1) != 0) {
    close();
    return false;
  }
  memcpy(buffer, data, bytes);
  cursor = buffer;
  remaining = bytes;
  return true;
}

const uint8_t *Player::decode() {
  while (remaining) {
    u32 used = 0;
    u32 result = h264bsdDecode(video, cursor, remaining, 0, &used);
    if (used > remaining || result >= H264BSD_ERROR)
      return nullptr;
    cursor += used;
    remaining -= used;
    if (result == H264BSD_HDRS_RDY) {
      // The decoder replays the first slice after reporting the SPS.
      if (h264bsdPicWidth(video) != panelWidth / 16 || h264bsdPicHeight(video) != codedHeight / 16)
        return nullptr;
      continue;
    }
    if (!used)
      return nullptr;
    if (result == H264BSD_PIC_RDY) {
      u32 id, key, damaged;
      auto picture = h264bsdNextOutputPicture(video, &id, &key, &damaged);
      return picture && !damaged ? picture : nullptr;
    }
  }
  return nullptr;
}

namespace {
// Reject tiny inter-frame changes, tapering to zero correction at motion edges.
inline int stable(int value, int previous, int limit) {
  const int delta = previous - value, distance = abs(delta);
  if (distance >= limit)
    return value;
  const int correction = std::min((distance + 1) / 2, (limit - distance + 1) / 3);
  return value + (delta < 0 ? -correction : correction);
}

// Limit the contribution of neighbours across ink lines and highlights.
inline int nearDelta(int delta) {
  const int distance = abs(delta);
  if (distance >= 24)
    return 0;
  return distance <= 12 ? delta : (delta < 0 ? -24 : 24) - delta;
}

inline int detail(const uint8_t *p) {
  const int v = *p;
  const int left = p[-1] - v, right = p[1] - v;
  const int up = p[-panelWidth] - v, down = p[panelWidth] - v;
  const int sum = nearDelta(left) + nearDelta(right) + nearDelta(up) + nearDelta(down);
  const int base = v + ((sum + 4) >> 3);
  // Keep smoothing flat colours. Add contrast only when the centre differs
  // from its neighbours' mean by more than 12 luma levels, with a hard cap.
  const int edge = -(left + right + up + down);
  if (abs(edge) <= 48)
    return base;
  const int boost = std::min(11, (abs(edge) - 48 + 8) / 16);
  return edge > 0 ? std::min(255, base + boost) : std::max(0, base - boost);
}

// Interpolate chroma samples at the centre of each 2x2 luma square.
// The nearest sample contributes 3/4 on each axis, the adjacent one 1/4.
inline int chroma(const uint8_t *p, int dx, int dy) {
  return ((9 * p[0] + 3 * (p[dx] + p[dy]) + p[dx + dy] + 8) >> 4) - 128;
}

inline int channel(int x) { return x < 0 ? 0 : x > 255 ? 255 : x; }

inline uint16_t rgb565(int y, int u, int v) {
  const int l = 298 * (y - 16) + 128;
  int r = channel((l + 409 * v) >> 8), g = channel((l - 100 * u - 208 * v) >> 8),
      b = channel((l + 516 * u) >> 8);
  // Round to the nearest LCD level instead of truncating low bits.
  return (((r * 249 + 1014) >> 11) << 11) | (((g * 253 + 505) >> 10) << 5) |
         ((b * 249 + 1014) >> 11);
}
} // namespace

bool Player::next(uint16_t *frame, bool mirrored) {
  const auto *f = decode();
  if (!f)
    return false;
  // I420 is stored as 160x176 plus two 80x88 planes. Skip the padded rows.
  const auto *u = f + planeSize;
  const auto *v = u + planeSize / 4;
  for (int i = 0; i < halfWidth * halfHeight; i++) {
    cb[i] = haveHistory ? stable(u[i], cb[i], 5) : u[i];
    cr[i] = haveHistory ? stable(v[i], cr[i], 5) : v[i];
  }
  for (int y = 0; y < height; ++y) {
    const int row = y * panelWidth;
    const int dy = (y == 0 || y == height - 1) ? 0 : (y & 1 ? halfWidth : -halfWidth);
    for (int x = 0; x < panelWidth; ++x) {
      const int i = row + x;
      const int dx = (x == 0 || x == panelWidth - 1) ? 0 : (x & 1 ? 1 : -1);
      const int c = (y / 2) * halfWidth + x / 2;
      const int l = dx && dy ? detail(f + i) : f[i];
      luma[i] = haveHistory ? stable(l, luma[i], 15) : l;
      frame[row + (mirrored ? panelWidth - 1 - x : x)] =
          rgb565(luma[i], chroma(cb + c, dx, dy), chroma(cr + c, dx, dy));
    }
  }
  haveHistory = true;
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
