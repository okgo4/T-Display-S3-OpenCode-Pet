#include "../src/player.h"
#include <cassert>
#include <cstdio>
#include <vector>
#include <set>

int main() {
  // Guard the shared half-screen buffer for every caption and connection.
  uint16_t guarded[sea::panelPixels + 2] = {};
  for (int mood = 0; mood < sea::MoodCount; ++mood) {
    for (int link = sea::NoUSB; link <= sea::WindowsPC; ++link) {
      sea::render(guarded + 1, sea::Mood(mood), sea::Link(link), 0x1234);
      assert(guarded[0] == 0 && guarded[sea::panelPixels + 1] == 0);
      assert(guarded[1] == 0x1234 && guarded[sea::panelPixels] == 0x1234);
    }
  }
  int total = 0;
  sea::Player player;
  assert(!player.open(nullptr, 0));
  assert(!player.next(guarded + 1, false));
  auto f = fopen(".pio/media.bin", "rb");
  assert(f);
  for (auto &clip : media::clips) {
    std::vector<uint8_t> bytes(clip.size);
    std::vector<uint16_t> first;
    fseek(f, clip.offset, SEEK_SET);
    assert(fread(bytes.data(), 1, clip.size, f) == clip.size);
    const auto original = bytes;
    assert(player.open(bytes.data(), clip.size));
    std::set<unsigned> checks;
    for (unsigned i = 0; i < clip.frames; i++) {
      auto frame = guarded + 1;
      if (!player.next(frame, false)) {
        fprintf(stderr, "clip %ld, frame %u of %u\n", &clip - media::clips, i, clip.frames);
        return 1;
      }
      if (i == 0)
        first.assign(frame, frame + sea::panelPixels);
      unsigned check = 0;
      for (int j = 0; j < sea::panelPixels; j++)
        check = check * 33 + frame[j];
      assert(!guarded[0] && !guarded[sea::panelPixels + 1]);
      checks.insert(check);
      ++total;
    }
    assert(checks.size() > 1);
    assert(!player.next(guarded + 1, false));
    assert(bytes == original);
    // Reopening must discard all temporal history, including when mirrored.
    assert(player.open(bytes.data(), clip.size));
    assert(player.next(guarded + 1, true));
    const auto mirrored = guarded + 1;
    for (int y = 0; y < sea::height; ++y) {
      const int row = y * sea::panelWidth;
      for (int x = 0; x < sea::panelWidth; ++x)
        assert(first[row + x] == mirrored[row + sea::panelWidth - 1 - x]);
    }
    player.close();
    assert(!player.next(guarded + 1, false));
  }
  fclose(f);
  sea::Schedule s;
  std::set<unsigned> idle, taps;
  for (int i = 0; i < 20000; i++) {
    s.ended();
    idle.insert(s.index);
  }
  assert(idle.size() == 66);
  for (int i = 0; i < 100; i++) {
    s.tap();
    taps.insert(s.index);
    s.ended();
    assert(s.index == sea::Idle);
  }
  assert(taps.size() == 5);
  assert(s.update(sea::Working));
  assert(!s.update(sea::Working));
  assert(s.update(sea::Approval));
  s.ended();
  assert(s.index == sea::Approval);
  assert(s.update(sea::Done));
  assert(!s.update(sea::Idle));
  assert(s.index == sea::Done);
  s.ended();
  assert(s.index == sea::Idle);
  printf("%u clips, %d frames, %zu idle actions, %zu taps passed\n", media::count, total,
         idle.size(), taps.size());
}
