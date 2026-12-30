#include "scene.h"
#include "labels.h"
#include <algorithm>

namespace sea {
namespace {
using Color = uint16_t;

constexpr Color rgb(uint32_t value) {
  return ((value >> 8) & 0xf800) | ((value >> 5) & 0x07e0) | ((value >> 3) & 31);
}

Color blend(Color background, Color foreground, int alpha) {
  auto channel = [alpha](int a, int b) { return (a * (255 - alpha) + b * alpha + 127) / 255; };
  int red = channel(background >> 11, foreground >> 11);
  int green = channel((background >> 5) & 63, (foreground >> 5) & 63);
  int blue = channel(background & 31, foreground & 31);
  return (red << 11) | (green << 5) | blue;
}

void box(Color *frame, int x, int y, int w, int h, Color color) {
  for (int row = y; row < y + h; ++row)
    std::fill_n(frame + row * panelWidth + x, w, color);
}

void text(Color *frame, const Label &label, int x, int y, Color color) {
  // Each byte of the font mask holds two 4-bit alpha values.
  for (int i = 0; i < label.w * label.h; ++i) {
    int alpha = (label.mask[i / 2] >> ((i & 1) ? 0 : 4)) & 15;
    if (!alpha)
      continue;
    Color &pixel = frame[(y + i / label.w) * panelWidth + x - label.w / 2 + i % label.w];
    pixel = blend(pixel, color, alpha * 17);
  }
}

void star(Color *frame, int x, int y) {
  box(frame, x - 2, y, 5, 1, rgb(0x828abe));
  box(frame, x, y - 2, 1, 5, rgb(0x828abe));
}

struct Caption {
  const Label *label;
  Color accent;
};

constexpr Caption captions[] = {{&idleLabel, rgb(0xc1b6ff)},     {&thinkingLabel, rgb(0x9bbdff)},
                                {&workingLabel, rgb(0x69e9ff)},  {&resultLabel, rgb(0x81eecc)},
                                {&approvalLabel, rgb(0xffce63)}, {&doneLabel, rgb(0x78ffc0)},
                                {&failedLabel, rgb(0xff93ab)}};
static_assert(sizeof(captions) / sizeof(*captions) == MoodCount, "Missing mood caption");
constexpr const Label *links[] = {&usbLabel, &offlineLabel, &linuxPCLabel, &windowsPCLabel};
} // namespace

void render(Color *frame, Mood mood, Link link, Color base) {
  const auto &caption = captions[mood];
  const auto &sub = *links[link];
  std::fill_n(frame, panelPixels, base);
  star(frame, 134, 23);
  star(frame, 30, 147);
  text(frame, brandLabel, 79, 33, rgb(0xdbe2ff));
  text(frame, *caption.label, 79, 69, caption.accent);
  box(frame, 79 - sub.w / 2 - 9, 121, 6, 6, link < LinuxPC ? rgb(0x858eae) : caption.accent);
  text(frame, sub, 85, 124 - sub.h / 2, rgb(0xc5ceee));
}
} // namespace sea
