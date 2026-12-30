#include "player.h"
#include <algorithm>

namespace sea {
bool Player::open(int index, uint8_t *data) {
  if (index < 0 || index >= fallbackCount || !data)
    return false;
  if (id >= 0)
    decoder.close();
  id = index;
  shown = 0;
  const auto &c = clips[index];
  scale = std::min(150 * 256 / (c.r - c.x), 158 * 256 / (c.b - c.y));
  left = panelWidth / 2 - ((c.r - c.x) * scale / 512);
  top = 164 - (c.b - c.y) * scale / 256;
  decoder.begin(GIF_PALETTE_RGB565_LE);
  return decoder.open(data, c.size, row) == 1;
}

void Player::row(GIFDRAW *line) {
  auto &p = *static_cast<Player *>(line->pUser);
  const auto &c = clips[p.id];
  int y = line->iY + line->y - c.y;
  int y0 = p.top + y * p.scale / 256, y1 = p.top + (y + 1) * p.scale / 256;
  if (y0 < 0 || y1 > height)
    return;
  for (int i = 0; i < line->iWidth; i++) {
    uint8_t color = line->pPixels[i];
    if (line->ucHasTransparency && color == line->ucTransparent)
      continue;
    int x = line->iX + i - c.x;
    int x0 = p.left + x * p.scale / 256, x1 = p.left + (x + 1) * p.scale / 256;
    if (x0 < 0 || x1 > panelWidth)
      continue;
    for (int yy = y0; yy < y1; yy++)
      for (int xx = x0; xx < x1; xx++)
        p.pixels[yy * panelWidth + xx] = line->pPalette[color];
  }
}

int Player::next(uint16_t *frame) {
  if (id < 0 || shown >= clips[id].frames)
    return -1;
  pixels = frame;
  int ms = 0;
  if (decoder.playFrame(false, &ms, this) < 0 || ms <= 0)
    return -1;
  ++shown;
  return ms;
}
} // namespace sea
