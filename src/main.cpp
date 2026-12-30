#include <Arduino.h>
#include <algorithm>
#include <Arduino_GFX_Library.h>
#include <esp_rom_crc.h>
#include <esp_partition.h>
#include "player.h"

SET_LOOP_TASK_STACK_SIZE(16384);

using namespace sea;
static const char *const names[] = {"idle",     "thinking", "working", "result",
                                    "approval", "done",     "failed"};
static Arduino_ESP32PAR8Q bus(7, 6, 8, 9, 39, 40, 41, 42, 45, 46, 47, 48);
static Arduino_ST7789 lcd(&bus, 5, 1, true, 170, 320, 35, 0, 35, 0);
static_assert(sizeof(names) / sizeof(*names) == MoodCount, "Missing protocol name");
constexpr uint8_t powerPin = 15, backlightPin = 38, rotatePin = 14, tapPin = 0;
constexpr uint32_t contactTimeoutMs = 5500, buttonIntervalMs = 50, helloIntervalMs = 950;
static uint16_t frame[panelPixels];
static Player player;
static Schedule schedule;
static const esp_partition_t *partition;
static Link linkState = NoUSB;
static uint32_t lastContact, lastKey, lastHello, nextFrameAt;
static bool flipped, pressed, tapped, panelDirty = true, opened;
static unsigned clicks, errors, displayed, frameNumber;
static uint16_t baseColor = 0x10c6;
static unsigned matchingRows;

static void drawPanel() {
  if (!panelDirty)
    return;
  render(frame, schedule.state, linkState, baseColor);
  lcd.draw16bitRGBBitmap(panelWidth, 0, frame, panelWidth, sea::height);
  panelDirty = false;
}

static void matchPanelColor() {
  // Only adopt a color that covers at least 80% of the last column.
  // A moving object touching the edge must never tint the whole status panel.
  int votes = 0;
  uint16_t candidate = 0;
  for (int y = 0; y < sea::height; y++) {
    uint16_t value = frame[(y + 1) * panelWidth - 1];
    if (!votes)
      candidate = value;
    votes += candidate == value ? 1 : -1;
  }
  matchingRows = 0;
  for (int y = 0; y < sea::height; y++)
    matchingRows += frame[(y + 1) * panelWidth - 1] == candidate;
  if (matchingRows * 5 >= sea::height * 4 && baseColor != candidate) {
    baseColor = candidate;
    panelDirty = true;
    drawPanel();
  }
}

static void restart() {
  opened = false;
  frameNumber = 0;
  nextFrameAt = millis();
}

static bool openClip() {
  if (!partition || schedule.index >= media::count)
    return false;
  const auto &clip = media::clips[schedule.index];
  spi_flash_mmap_handle_t handle;
  const void *mapping;
  if (esp_partition_mmap(partition, clip.offset, clip.size, SPI_FLASH_MMAP_DATA, &mapping,
                         &handle) != ESP_OK)
    return false;
  const auto *data = static_cast<const uint8_t *>(mapping);
  // Player::open copies the clip, so the mapping is only needed during loading.
  bool loaded = esp_rom_crc32_le(0, data, clip.size) == clip.crc && player.open(data, clip.size);
  spi_flash_munmap(handle);
  return loaded;
}

static void tick(uint32_t now) {
  if (int32_t(now - nextFrameAt) < 0)
    return;
  if (opened && frameNumber >= media::clips[schedule.index].frames) {
    schedule.ended();
    restart();
  }
  if (!opened)
    opened = openClip();
  if (!opened || !player.next(frame, schedule.mirror)) {
    errors++;
    restart();
    nextFrameAt += 1000;
    Serial.printf("MEDIA ERROR %u\n", schedule.index);
    return;
  }
  lcd.draw16bitRGBBitmap(0, 0, frame, panelWidth, sea::height);
  matchPanelColor();
  ++displayed;
  ++frameNumber;
  if (int32_t(now - nextFrameAt) > 1000 / media::fps)
    nextFrameAt = now;
  nextFrameAt += (frameNumber * 1000 / media::fps) - ((frameNumber - 1) * 1000 / media::fps);
}

static void setState(Mood next, Link pc) {
  if (linkState != pc || schedule.state != next)
    panelDirty = true;
  linkState = pc;
  lastContact = millis();
  if (schedule.update(next))
    restart();
  if (pc == NoUSB)
    schedule.manual = -1;
  drawPanel();
}

static void receiveCommand(const char *msg) {
  if (!strcmp(msg, "COLOR")) {
    Serial.printf("COLOR %04x %u/%d\n", baseColor, matchingRows, sea::height);
    return;
  }
  int id;
  char extra;
  if (sscanf(msg, "SELECT %d %c", &id, &extra) == 1 && id >= -1 && id < int(media::count)) {
    if (schedule.manual != id && schedule.state == Idle) {
      schedule.index = id < 0 ? 0 : id;
      schedule.mirror = false;
      restart();
    }
    schedule.manual = id;
    Serial.printf("ACK SELECT %d\n", id);
    return;
  }
  char state[12], platform[8];
  if (sscanf(msg, "WHALE/1 %11s %7s %c", state, platform, &extra) != 2)
    return;
  Link pc;
  if (!strcmp(platform, "WIN"))
    pc = WindowsPC;
  else if (!strcmp(platform, "LINUX"))
    pc = LinuxPC;
  else
    return;
  id = 0;
  if (!strcmp(state, "offline"))
    pc = NoClient;
  else {
    while (id < MoodCount && strcmp(state, names[id]))
      id++;
    if (id == MoodCount)
      return;
  }
  setState(Mood(id), pc);
  Serial.printf("PLAY %u %u %u %u 3 0 %u\n", schedule.index, frameNumber, displayed, errors,
                clicks);
  Serial.printf("ACK %s\n", msg);
}

static void readSerial() {
  static char line[80];
  static size_t length;
  for (int i = 0; i < 160 && Serial.available(); i++) {
    int c = Serial.read();
    if (c == '\n') {
      if (length < sizeof(line)) {
        line[length] = '\0';
        receiveCommand(line);
      }
      length = 0;
    } else if (c >= 0 && c != '\r' && length < sizeof(line))
      line[length++] = char(c);
  }
}

void setup() {
  pinMode(powerPin, OUTPUT);
  digitalWrite(powerPin, HIGH);
  pinMode(backlightPin, OUTPUT);
  digitalWrite(backlightPin, LOW);
  pinMode(rotatePin, INPUT_PULLUP);
  pinMode(tapPin, INPUT_PULLUP);
  Serial.begin(115200);
  if (!lcd.begin()) {
    for (;;) {
      Serial.println("WHALE/1 LCD ERROR");
      delay(1000);
    }
  }
  lcd.setRotation(1);
  srand(esp_random());
  partition = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "media");
  drawPanel();
  tick(millis());
  digitalWrite(backlightPin, HIGH);
}

void loop() {
  readSerial();
  uint32_t now = millis();
  if (now - lastHello >= helloIntervalMs) {
    Serial.println("WHALE/1 READY");
    lastHello = now;
  }
  if (linkState != NoUSB && now - lastContact > contactTimeoutMs)
    setState(Idle, NoUSB);
  if (now - lastKey >= buttonIntervalMs) {
    lastKey = now;
    bool flip = digitalRead(rotatePin) == LOW, tap = digitalRead(tapPin) == LOW;
    if (flip && !pressed) {
      flipped = !flipped;
      lcd.setRotation(flipped ? 3 : 1);
      panelDirty = true;
      drawPanel();
    }
    if (tap && !tapped && schedule.state == Idle) {
      ++clicks;
      schedule.tap();
      restart();
    }
    pressed = flip;
    tapped = tap;
  }
  tick(now);
  delay(1);
}
