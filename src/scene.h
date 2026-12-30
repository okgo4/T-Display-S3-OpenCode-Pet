#pragma once
#include <stdint.h>

namespace sea {
enum Mood { Idle, Thinking, Working, Result, Approval, Done, Failed, MoodCount };

enum Link { NoUSB, NoClient, LinuxPC, WindowsPC };

// The LCD uses two side-by-side panels, drawn with one shared buffer.
constexpr int panelWidth = 160, height = 170;
constexpr int panelPixels = panelWidth * height;
void render(uint16_t *frame, Mood mood, Link link, uint16_t base = 0x10c6);
} // namespace sea
