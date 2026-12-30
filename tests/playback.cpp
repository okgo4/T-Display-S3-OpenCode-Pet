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
  auto f = fopen(".pio/media.bin", "rb");
  assert(f);
  for (auto &clip : media::clips) {
    std::vector<uint8_t> bytes(clip.size);
    fseek(f, clip.offset, SEEK_SET);
    assert(fread(bytes.data(), 1, clip.size, f) == clip.size);
    assert(player.open(bytes.data(), clip.size));
    std::set<unsigned> checks;
    for (unsigned i = 0; i < clip.frames; i++) {
      auto frame = guarded + 1;
      if (!player.next(frame, false)) {
        fprintf(stderr, "clip %ld, frame %u of %u\n", &clip - media::clips, i, clip.frames);
        return 1;
      }
      unsigned check = 0;
      for (int j = 0; j < sea::panelPixels; j++)
        check = check * 33 + frame[j];
      assert(!guarded[0] && !guarded[sea::panelPixels + 1]);
      checks.insert(check);
      ++total;
    }
    assert(checks.size() > 1);
    player.close();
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
