#include <Arduino.h>
#include <algorithm>
#include <Arduino_GFX_Library.h>
#include <esp_rom_crc.h>
#include <esp_jpg_decode.h>
#include "player.h"

using namespace sea;
extern "C" uint8_t clip0[], clip1[], clip2[], clip3[], clip4[], clip5[], clip6[];
static uint8_t *const local[] = {clip0, clip1, clip2, clip3, clip4, clip5, clip6};
static const char *const names[] = {"idle",     "thinking", "working", "result",
                                    "approval", "done",     "failed"};
static Arduino_ESP32PAR8Q bus(7, 6, 8, 9, 39, 40, 41, 42, 45, 46, 47, 48);
static Arduino_ST7789 lcd(&bus, 5, 1, true, 170, 320, 35, 0, 35, 0);
static_assert(sizeof(local) / sizeof(*local) == MoodCount, "Missing fallback GIF");
static_assert(sizeof(names) / sizeof(*names) == MoodCount, "Missing protocol name");
static_assert(fallbackCount == MoodCount, "Fallback catalog mismatch");

constexpr uint8_t powerPin = 15, backlightPin = 38, rotatePin = 14, tapPin = 0;
constexpr uint32_t frameTimeoutMs = 300, videoTimeoutMs = 900, contactTimeoutMs = 5500;
constexpr uint32_t buttonIntervalMs = 50, helloIntervalMs = 950;
static uint16_t frame[panelPixels];
static Player player;
static Mood mood = Idle, lastMood = Idle;
static Link linkState = NoUSB;
static uint32_t lastContact, lastKey, lastHello, nextFrameAt, lastVideo, lastByte;
static bool flipped, pressed, tapped, video, panelDirty = true;
static unsigned clicks, errors, displayed, clipId, frameNumber;
static char line[80];
static size_t lineLength;
static uint8_t jpeg[16384];
static unsigned jpegSize, jpegReceived, checksum, incomingId, incomingFrame;
static bool correctSize;
// Match the LCD's decoded RGB565 background, including JPEG conversion rounding.
static uint16_t baseColor = 0x10c6;
static unsigned matchingRows;

static void drawPanel() {
  if (!panelDirty)
    return;
  render(frame, mood, linkState, baseColor);
  lcd.draw16bitRGBBitmap(panelWidth, 0, frame, panelWidth, sea::height);
  panelDirty = false;
}

static void startLocal() {
  video = false;
  if (!player.open(mood, local[mood]))
    ++errors;
  nextFrameAt = millis();
}

static void advanceLocal(uint32_t now) {
  if (player.shown >= clips[player.id].frames) {
    if (mood == Done || mood == Failed) {
      mood = Idle;
      panelDirty = true;
    }
    startLocal();
  }
  drawPanel();
  std::fill_n(frame, panelPixels, baseColor);
  int ms = player.next(frame);
  if (ms < 0) {
    ++errors;
    startLocal();
    nextFrameAt = now + 100;
    return;
  }
  lcd.draw16bitRGBBitmap(0, 0, frame, panelWidth, sea::height);
  if (int32_t(now - nextFrameAt) > ms)
    nextFrameAt = now;
  nextFrameAt += ms;
}

static void setState(Mood next, Link pc) {
  if (linkState != pc)
    panelDirty = true;
  linkState = pc;
  lastContact = millis();
  if (lastMood != next) {
    lastMood = mood = next;
    panelDirty = true;
    if (!video)
      startLocal();
  }
  drawPanel();
}

static size_t readJpeg(void *, size_t off, uint8_t *dst, size_t n) {
  if (off > jpegReceived || n > jpegReceived - off)
    return 0;
  if (dst)
    memcpy(dst, jpeg + off, n);
  return n;
}

static bool paintJpeg(void *, uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint8_t *rgb) {
  if (!rgb) {
    correctSize = w == panelWidth && h == sea::height;
    return correctSize;
  }
  if (!correctSize || x + w > panelWidth || y + h > sea::height)
    return false;
  for (int j = 0; j < h; j++)
    for (int i = 0; i < w; i++, rgb += 3)
      frame[(y + j) * panelWidth + x + i] =
          ((rgb[0] & 248) << 8) | ((rgb[1] & 252) << 3) | (rgb[2] >> 3);
  return true;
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

static void displayVideo() {
  correctSize = false;
  if (esp_rom_crc32_le(0, jpeg, jpegReceived) != checksum ||
      esp_jpg_decode(jpegReceived, JPG_SCALE_NONE, readJpeg, paintJpeg, nullptr) != ESP_OK ||
      !correctSize) {
    ++errors;
    Serial.println("BAD");
    return;
  }
  lcd.draw16bitRGBBitmap(0, 0, frame, panelWidth, sea::height);
  matchPanelColor();
  video = true;
  lastVideo = millis();
  clipId = incomingId;
  frameNumber = incomingFrame;
  Serial.printf("V %u %u\n", ++displayed, clicks);
}

static void receiveCommand(const char *msg) {
  if (!strcmp(msg, "COLOR")) {
    Serial.printf("COLOR %04x %u/%d\n", baseColor, matchingRows, sea::height);
    return;
  }
  if (!strncmp(msg, "FRAME ", 6)) {
    unsigned len;
    if (sscanf(msg, "FRAME %u %u %u %u", &incomingId, &incomingFrame, &len, &checksum) == 4 &&
        len > 0 && len <= sizeof(jpeg) && incomingId < catalogCount) {
      jpegSize = len;
      jpegReceived = 0;
    }
    return;
  }
  char state[12], platform[8], extra;
  if (sscanf(msg, "WHALE/1 %11s %7s %c", state, platform, &extra) != 2)
    return;
  Link pc;
  if (!strcmp(platform, "WIN"))
    pc = WindowsPC;
  else if (!strcmp(platform, "LINUX"))
    pc = LinuxPC;
  else
    return;
  int id = 0;
  if (!strcmp(state, "offline"))
    pc = NoClient;
  else {
    while (id < MoodCount && strcmp(state, names[id]))
      id++;
    if (id == MoodCount)
      return;
  }
  setState(Mood(id), pc);
  Serial.printf("PLAY %u %u %u %u 2 %u %u\n", video ? clipId : unsigned(player.id),
                video ? frameNumber : unsigned(player.shown), displayed, errors, video, clicks);
  Serial.printf("ACK %s\n", msg);
}

void setup() {
  pinMode(powerPin, OUTPUT);
  digitalWrite(powerPin, HIGH);
  pinMode(backlightPin, OUTPUT);
  digitalWrite(backlightPin, LOW);
  pinMode(rotatePin, INPUT_PULLUP);
  pinMode(tapPin, INPUT_PULLUP);
  Serial.setRxBufferSize(18432);
  Serial.begin(115200);
  if (!lcd.begin()) {
    for (;;) {
      Serial.println("WHALE/1 LCD ERROR");
      delay(1000);
    }
  }
  lcd.setRotation(1);
  startLocal();
  advanceLocal(nextFrameAt);
  digitalWrite(backlightPin, HIGH);
}

// Lines carry control commands. A FRAME header switches to binary input
// for exactly the advertised byte count, including any embedded newlines.
static void readSerial() {
  uint8_t input[256];
  if (jpegSize && millis() - lastByte > frameTimeoutMs) {
    jpegSize = 0;
    lineLength = 0;
  }
  for (int batch = 0; batch < 72; batch++) {
    size_t n = Serial.read(input, sizeof(input));
    if (n)
      lastByte = millis();
    for (size_t i = 0; i < n; i++) {
      int c = input[i];
      if (jpegSize) {
        jpeg[jpegReceived++] = c;
        if (jpegReceived == jpegSize) {
          jpegSize = 0;
          displayVideo();
        }
      } else if (c == '\n') {
        if (lineLength < sizeof(line)) {
          line[lineLength] = '\0';
          receiveCommand(line);
        }
        lineLength = 0;
      } else if (c != '\r' && lineLength < sizeof(line))
        line[lineLength++] = char(c);
    }
    if (n < sizeof(input))
      break;
  }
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
    if (tap && !tapped && mood == Idle)
      ++clicks;
    pressed = flip;
    tapped = tap;
  }
  if (video && now - lastVideo > videoTimeoutMs)
    startLocal();
  if (!video && int32_t(now - nextFrameAt) >= 0)
    advanceLocal(now);
  delay(1);
}
