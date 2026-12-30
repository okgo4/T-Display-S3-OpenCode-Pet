#include "../src/player.h"
#include <cstdio>
#include <cassert>
#include <set>
#include <algorithm>
static sea::Player player;
static uint16_t frame[sea::panelPixels];
static unsigned char data[900000];

int main(int argc, char **argv) {
  assert(argc == fallbackCount + 1);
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
  for (int id = 0; id < argc - 1; id++) {
    FILE *f = fopen(argv[id + 1], "rb");
    assert(f && fread(data, 1, sizeof(data), f) == clips[id].size);
    fclose(f);
    assert(player.open(id, data));
    int ms = 0;
    std::set<unsigned> values;
    for (int j = 0; j < clips[id].frames; j++) {
      std::fill_n(frame, sea::panelPixels, 0x10c6);
      int delay = player.next(frame);
      if (delay <= 0) {
        fprintf(stderr, "bad frame %d at id=%d\n", j, id);
        return 1;
      }
      ms += delay;
      unsigned digest = 0;
      for (int k = 0; k < sea::panelPixels; k++)
        if (frame[k] != 0x10c6) {
          digest = digest * 33 + frame[k] + k;
        }
      values.insert(digest);
      total++;
    }
    if (values.size() < 2 || ms != clips[id].ms) {
      fprintf(stderr, "clip %d: variants=%d, ms=%d\n", id, (int)values.size(), ms);
      return 2;
    }
  }
  printf("%d clips, %d frames decoded and timed successfully\n", argc - 1, total);
}
