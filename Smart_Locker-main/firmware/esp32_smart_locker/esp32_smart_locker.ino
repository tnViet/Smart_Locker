#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <time.h>
#include <SPI.h>
#include <MFRC522.h>
#include <Wire.h>
#include <ArduinoJson.h>

#include "config.h"

#if defined(USE_LCD1602_I2C)
  #include <LiquidCrystal_I2C.h>
  LiquidCrystal_I2C lcd(LCD_I2C_ADDR, LCD_COLUMNS, LCD_ROWS);
#elif defined(USE_OLED_SSD1306)
  #include <Adafruit_GFX.h>
  #include <Adafruit_SSD1306.h>
  Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, -1);
#endif

// Đối tượng phần cứng
MFRC522 rfid(RFID_SS_PIN, RFID_RST_PIN);
Preferences preferences;

// Chu kỳ hệ thống
unsigned long lastHeartbeatMillis  = 0;
unsigned long lastSensorPollMillis = 0;
unsigned long lastCardScanMillis   = 0;
const unsigned long CARD_SCAN_COOLDOWN_MS   = 2000;
const unsigned long SENSOR_POLL_INTERVAL_MS = 250;

// Trạng thái thực tế của 2 ngăn (chỉ số 1 và 2)
uint32_t activeSessionId[3] = {0, 0, 0};
String   compStatus[3]      = {"FREE", "FREE", "FREE"};
bool     lastDoorClosed[3]  = {true, true, true};
bool     lastHasItem[3]     = {false, false, false};

// ==============================================================================
// CẤU TRÚC BẢN GHI NVS 16-BYTE (ĐỒNG BỘ VỚI BACKEND)
// ==============================================================================
typedef struct __attribute__((packed)) {
  uint8_t  event_type;   // 1:DOOR_OPENED, 2:DOOR_CLOSED, 3:ITEM_IN, 4:ITEM_OUT, 5:DOOR_TIMEOUT, 6:LOCK_FAILED, 7:BOOT, 8:CARD_READ_FAIL
  uint8_t  compartment;  // 0, 1 hoặc 2
  uint8_t  flags;        // bit0: has_item, bit1: door_closed, bit2: synced, bit3: offline
  uint8_t  checksum;     // XOR các byte còn lại
  uint32_t session_id;   // Little-endian
  uint32_t device_time;  // Unix timestamp (giây)
  uint32_t req_seq;      // Số thứ tự request_id
} ban_ghi_t;

static_assert(sizeof(ban_ghi_t) == 16, "Ban ghi NVS phai dung 16 byte");

uint8_t eventTypeToCode(const char* eventType) {
  if (strcmp(eventType, "DOOR_OPENED") == 0)    return 1;
  if (strcmp(eventType, "DOOR_CLOSED") == 0)    return 2;
  if (strcmp(eventType, "ITEM_IN") == 0)        return 3;
  if (strcmp(eventType, "ITEM_OUT") == 0)       return 4;
  if (strcmp(eventType, "DOOR_TIMEOUT") == 0)   return 5;
  if (strcmp(eventType, "LOCK_FAILED") == 0)    return 6;
  if (strcmp(eventType, "BOOT") == 0)           return 7;
  if (strcmp(eventType, "CARD_READ_FAIL") == 0) return 8;
  return 0;
}

const char* codeToEventType(uint8_t code) {
  switch (code) {
    case 1: return "DOOR_OPENED";
    case 2: return "DOOR_CLOSED";
    case 3: return "ITEM_IN";
    case 4: return "ITEM_OUT";
    case 5: return "DOOR_TIMEOUT";
    case 6: return "LOCK_FAILED";
    case 7: return "BOOT";
    case 8: return "CARD_READ_FAIL";
    default: return "BOOT";
  }
}

uint8_t calcChecksum(const ban_ghi_t* r) {
  const uint8_t* b = (const uint8_t*)r;
  uint8_t x = 0;
  for (int i = 0; i < 16; i++) {
    if (i == 3) continue;
    x ^= b[i];
  }
  return x;
}

// ==============================================================================
// 1. MODULE ÂM THANH / CẢNH BÁO (ĐÃ TẮT THEO CONFIG)
// ==============================================================================
void beep(int ms = 80) {
#if ENABLE_BUZZER
  digitalWrite(BUZZER_PIN, HIGH);
  delay(ms);
  digitalWrite(BUZZER_PIN, LOW);
#endif
}

void beepDouble() {
#if ENABLE_BUZZER
  beep(60);
  delay(60);
  beep(60);
#endif
}

void beepError() {
#if ENABLE_BUZZER
  beep(200);
  delay(100);
  beep(200);
#endif
}

// ==============================================================================
// 2. MODULE HIỂN THỊ OLED GME12864-49 (128x64 I2C)
// ==============================================================================
void displayInit() {
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
#if defined(USE_LCD1602_I2C)
  lcd.init();
  lcd.backlight();
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Smart Locker");
  lcd.setCursor(0, 1);
  lcd.print("Khoi dong...");
#elif defined(USE_OLED_SSD1306)
  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR)) {
    if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3D)) {
      Serial.println("[OLED] Loi: Khong tim thay man hinh OLED GME12864-49!");
    }
  }
  display.clearDisplay();
  display.fillRect(0, 0, 128, 15, SSD1306_WHITE);
  display.setTextSize(1);
  display.setTextColor(SSD1306_BLACK, SSD1306_WHITE);
  display.setCursor(16, 4);
  display.println("SMART LOCKER IoT");
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(16, 32);
  display.println("Dang khoi dong...");
  display.display();
#endif
}

// Hiển thị màn hình thông báo 3 dòng rõ ràng trên OLED
void showStepScreen(const char* title, const char* line1, const char* line2 = "", const char* line3 = "") {
  Serial.printf("[OLED] [%s] %s | %s | %s\n", title, line1, line2, line3);
#if defined(USE_LCD1602_I2C)
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(line1);
  lcd.setCursor(0, 1);
  lcd.print(strlen(line2) > 0 ? line2 : title);
#elif defined(USE_OLED_SSD1306)
  display.clearDisplay();
  display.fillRect(0, 0, 128, 14, SSD1306_WHITE);
  display.setTextSize(1);
  display.setTextColor(SSD1306_BLACK, SSD1306_WHITE);
  display.setCursor(6, 3);
  display.println(title);

  display.setTextColor(SSD1306_WHITE);
  display.setCursor(2, 20);
  display.println(line1);
  if (strlen(line2) > 0) {
    display.setCursor(2, 35);
    display.println(line2);
  }
  if (strlen(line3) > 0) {
    display.setCursor(2, 50);
    display.println(line3);
  }
  display.display();
#endif
}

void showMessage(const char* line1, const char* line2 = "") {
  showStepScreen("SMART LOCKER", line1, line2, "");
}

// ==============================================================================
// BỘ SINH MÃ QR VERSION 2 (25x25 Ô, ECC LEVEL L) TÍCH HỢP SẴN CHO MÀN GME12864-49
// Không cần cài thêm thư viện ngoài! Vẽ 2x2 pixel mỗi ô (50x50px) bên trái màn OLED,
// bên phải hiển thị Số ngăn, Số tiền, Mã giao dịch, hướng dẫn Quét QR hoặc Tiền mặt.
// ==============================================================================
static int qrAlnumVal(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'A' && c <= 'Z') return c - 'A' + 10;
  if (c >= 'a' && c <= 'z') return c - 'a' + 10;
  switch (c) {
    case ' ': return 36; case '$': return 37; case '%': return 38;
    case '*': return 39; case '+': return 40; case '-': return 41;
    case '.': return 42; case '/': return 43; case ':': return 44;
    default:  return 36;
  }
}

static void qrAppendBits(uint8_t* data, int& bitPos, uint32_t val, int nbits) {
  for (int i = nbits - 1; i >= 0; i--) {
    if ((val >> i) & 1) {
      data[bitPos >> 3] |= (1 << (7 - (bitPos & 7)));
    }
    bitPos++;
  }
}

static void buildQrV2Grid(const char* text, uint8_t grid[25][25]) {
  uint8_t isFunc[25][25];
  memset(grid, 0, 25 * 25);
  memset(isFunc, 0, 25 * 25);

  // 1. Mã hóa chuỗi Alphanumeric vào 34 byte dữ liệu (QR Version 2-L)
  uint8_t codewords[44];
  memset(codewords, 0, sizeof(codewords));
  int len = strlen(text);
  if (len > 47) len = 47;

  int bitPos = 0;
  qrAppendBits(codewords, bitPos, 0b0010, 4); // Alphanumeric Mode
  qrAppendBits(codewords, bitPos, len, 9);    // 9-bit char count
  for (int i = 0; i < len; i += 2) {
    if (i + 1 < len) {
      int v = qrAlnumVal(text[i]) * 45 + qrAlnumVal(text[i + 1]);
      qrAppendBits(codewords, bitPos, v, 11);
    } else {
      qrAppendBits(codewords, bitPos, qrAlnumVal(text[i]), 6);
    }
  }
  int rem = 34 * 8 - bitPos;
  if (rem > 4) rem = 4;
  qrAppendBits(codewords, bitPos, 0, rem);
  while (bitPos & 7) qrAppendBits(codewords, bitPos, 0, 1);
  uint8_t padByte = 0xEC;
  while ((bitPos >> 3) < 34) {
    codewords[bitPos >> 3] = padByte;
    bitPos += 8;
    padByte = (padByte == 0xEC) ? 0x11 : 0xEC;
  }

  // 2. Tính 10 byte sửa lỗi Reed-Solomon trên GF(256) (đa thức 0x11D)
  uint8_t gfExp[512], gfLog[256];
  int x = 1;
  for (int i = 0; i < 255; i++) {
    gfExp[i] = x;
    gfLog[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11D;
  }
  for (int i = 255; i < 512; i++) gfExp[i] = gfExp[i - 255];

  const uint8_t gen[10] = {216, 194, 159, 111, 199, 94, 95, 113, 157, 193};
  uint8_t ecc[10];
  memset(ecc, 0, sizeof(ecc));
  for (int i = 0; i < 34; i++) {
    uint8_t factor = codewords[i] ^ ecc[0];
    memmove(&ecc[0], &ecc[1], 9);
    ecc[9] = 0;
    if (factor != 0) {
      for (int j = 0; j < 10; j++) {
        ecc[j] ^= gfExp[gfLog[gen[j]] + gfLog[factor]];
      }
    }
  }
  memcpy(&codewords[34], ecc, 10);

  // 3. Vẽ các mẫu định vị Finder Patterns (3 góc), Alignment Pattern (18,18) & Timing
  auto setFinder = [&](int r0, int c0) {
    for (int dr = -1; dr <= 7; dr++) {
      for (int dc = -1; dc <= 7; dc++) {
        int r = r0 + dr, c = c0 + dc;
        if (r >= 0 && r < 25 && c >= 0 && c < 25) {
          bool dark = (dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6) &&
                      (dr == 0 || dr == 6 || dc == 0 || dc == 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
          grid[r][c] = dark ? 1 : 0;
          isFunc[r][c] = 1;
        }
      }
    }
  };
  setFinder(0, 0);
  setFinder(0, 18);
  setFinder(18, 0);

  for (int dr = -2; dr <= 2; dr++) {
    for (int dc = -2; dc <= 2; dc++) {
      bool dark = (abs(dr) == 2 || abs(dc) == 2 || (dr == 0 && dc == 0));
      grid[18 + dr][18 + dc] = dark ? 1 : 0;
      isFunc[18 + dr][18 + dc] = 1;
    }
  }

  for (int i = 8; i < 17; i++) {
    grid[6][i] = (i % 2 == 0) ? 1 : 0; isFunc[6][i] = 1;
    grid[i][6] = (i % 2 == 0) ? 1 : 0; isFunc[i][6] = 1;
  }

  // Đặt trước vùng Format Info & Dark Module
  for (int i = 0; i < 9; i++) {
    if (i != 6) { isFunc[8][i] = 1; isFunc[i][8] = 1; }
  }
  for (int i = 17; i < 25; i++) {
    isFunc[8][i] = 1;
    isFunc[i][8] = 1;
  }
  grid[17][8] = 1; // Dark module

  // 4. Điền 44 byte dữ liệu + ECC theo đường zíc-zắc kèm Mask 0 ((r + c) % 2 == 0)
  int bitIdx = 0;
  int totalBits = 44 * 8;
  bool upward = true;
  for (int right = 24; right >= 1; right -= 2) {
    if (right == 6) right = 5;
    for (int vert = 0; vert < 25; vert++) {
      int r = upward ? (24 - vert) : vert;
      for (int j = 0; j < 2; j++) {
        int c = right - j;
        if (!isFunc[r][c]) {
          bool bit = false;
          if (bitIdx < totalBits) {
            bit = ((codewords[bitIdx >> 3] >> (7 - (bitIdx & 7))) & 1) != 0;
            bitIdx++;
          }
          if (((r + c) & 1) == 0) bit = !bit; // Mask 0
          grid[r][c] = bit ? 1 : 0;
        }
      }
    }
    upward = !upward;
  }

  // 5. Ghi 15 bit Format Info cho ECC Level L + Mask 0 (0x77C4)
  const uint16_t fmt = 0x77C4;
  const int r1[15] = {8,8,8,8,8,8,8,8,7,5,4,3,2,1,0};
  const int c1[15] = {0,1,2,3,4,5,7,8,8,8,8,8,8,8,8};
  const int r2[15] = {24,23,22,21,20,19,18,8,8,8,8,8,8,8,8};
  const int c2[15] = {8,8,8,8,8,8,8,17,18,19,20,21,22,23,24};
  for (int i = 0; i < 15; i++) {
    uint8_t b = (fmt >> (14 - i)) & 1;
    grid[r1[i]][c1[i]] = b;
    grid[r2[i]][c2[i]] = b;
  }
}

void showQrPaymentScreen(int compartment, int fee, const char* qrUrl, int remainSec) {
  const char* payCode = qrUrl;
  const char* lastSlash = strrchr(qrUrl, '/');
  if (lastSlash != nullptr && strlen(lastSlash + 1) > 0) {
    payCode = lastSlash + 1;
  }

#if defined(USE_OLED_SSD1306)
  uint8_t qrGrid[25][25];
  buildQrV2Grid(qrUrl, qrGrid);

  display.clearDisplay();
  // Khung trắng Quiet-Zone 56x56 bên trái màn hình (x=1..56, y=4..59)
  display.fillRect(1, 4, 56, 56, SSD1306_WHITE);
  // Vẽ mã QR 25x25 với kích thước 2x2 pixel mỗi ô (50x50px)
  for (int r = 0; r < 25; r++) {
    for (int c = 0; c < 25; c++) {
      if (qrGrid[r][c]) {
        display.fillRect(4 + c * 2, 7 + r * 2, 2, 2, SSD1306_BLACK);
      }
    }
  }

  // Bên phải màn hình (x=60..127): Thông tin phí, mã CK & 2 phương thức (Quét QR / Tiền mặt)
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);

  display.setCursor(60, 3);
  display.printf("NGAN SO %d", compartment);

  display.setCursor(60, 15);
  display.printf("%d VND", fee);

  display.setCursor(60, 27);
  display.printf("Ma:%s", payCode);

  display.setCursor(60, 40);
  display.print("1.Quet QR");

  display.setCursor(60, 52);
  display.printf("2.TM(%ds)", remainSec > 0 ? remainSec : 0);

  display.display();
#else
  char l1[20], l2[20];
  snprintf(l1, sizeof(l1), "Phi:%dd #%s", fee, payCode);
  snprintf(l2, sizeof(l2), "QR/TienMat(%ds)", remainSec);
  showMessage(l1, l2);
#endif
}

// Màn hình chờ: Báo rõ "MỜI QUÉT THẺ" và hiển thị trạng thái thực tế của 2 ngăn
void showIdleStatus() {
#if defined(USE_OLED_SSD1306)
  display.clearDisplay();

  // Thanh banner nổi bật nhắc người dùng quét thẻ
  display.fillRect(0, 0, 128, 15, SSD1306_WHITE);
  display.setTextSize(1);
  display.setTextColor(SSD1306_BLACK, SSD1306_WHITE);
  display.setCursor(10, 4);
  display.println(">> MOI QUET THE <<");

  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 20);
  display.printf("Ngan 1:%-4s|%-5s", lastDoorClosed[1] ? "DONG" : "MO", lastHasItem[1] ? "CO DO" : "TRONG");

  display.setCursor(0, 34);
  display.printf("Ngan 2:%-4s|%-5s", lastDoorClosed[2] ? "DONG" : "MO", lastHasItem[2] ? "CO DO" : "TRONG");

  display.drawFastHLine(0, 47, 128, SSD1306_WHITE);
  display.setCursor(4, 52);
  display.println("Quet the: Gui/Lay do");
  display.display();
#else
  showMessage("Moi quet the!", "Gui / Lay do");
#endif
}

// ==============================================================================
// 3. MODULE THỜI GIAN VÀ BỘ ĐẾM NVS (ISO 8601 & REQUEST_ID)
// ==============================================================================
void setupTime() {
  configTime(7 * 3600, 0, "pool.ntp.org", "time.google.com");
  Serial.print("[TIME] Dang dong bo gio NTP...");
  struct tm timeinfo;
  int retry = 0;
  while (!getLocalTime(&timeinfo) && retry < 15) {
    Serial.print(".");
    delay(400);
    retry++;
  }
  Serial.println();
}

uint32_t getCurrentUnixTime() {
  time_t now;
  time(&now);
  if (now < 1700000000) {
    return 1794900000 + (millis() / 1000);
  }
  return (uint32_t)now;
}

void formatUnixToIso8601(uint32_t ts, char* buffer, size_t maxLen) {
  time_t raw = (time_t)(ts + 7 * 3600);
  struct tm* ti = gmtime(&raw);
  strftime(buffer, maxLen, "%Y-%m-%dT%H:%M:%S+07:00", ti);
}

void getDeviceTime(char* buffer, size_t maxLen) {
  struct tm timeinfo;
  if (!getLocalTime(&timeinfo)) {
    formatUnixToIso8601(getCurrentUnixTime(), buffer, maxLen);
    return;
  }
  strftime(buffer, maxLen, "%Y-%m-%dT%H:%M:%S+07:00", &timeinfo);
}

uint32_t nextSeqNumber() {
  preferences.begin("locker", false);
  uint32_t seq = preferences.getUInt("req_seq", 0);
  seq++;
  if (seq > 999999) seq = 1;
  preferences.putUInt("req_seq", seq);
  preferences.end();
  return seq;
}

void formatRequestId(uint32_t seq, char* buffer, size_t maxLen) {
  snprintf(buffer, maxLen, "%s-%06u", DEVICE_ID, seq);
}

void getNextRequestId(char* buffer, size_t maxLen) {
  formatRequestId(nextSeqNumber(), buffer, maxLen);
}

// ==============================================================================
// 4. HÀNG ĐỢI SỰ KIỆN OFFLINE TRONG NVS (GỬI BÙ QUA /events/batch)
// ==============================================================================
uint16_t getPendingLogCount() {
  preferences.begin("locker", true);
  uint16_t head = preferences.getUShort("log_head", 0);
  uint16_t tail = preferences.getUShort("log_tail", 0);
  preferences.end();
  if (tail >= head) return tail - head;
  return (200 - head) + tail;
}

void saveOfflineEvent(uint8_t eventTypeCode, uint8_t compartment, bool hasItem, bool doorClosed, uint32_t sessionId, uint32_t unixTime, uint32_t seq) {
  ban_ghi_t rec;
  rec.event_type  = eventTypeCode;
  rec.compartment = compartment;
  rec.flags       = (hasItem ? 0x01 : 0x00) | (doorClosed ? 0x02 : 0x00) | 0x08;
  rec.checksum    = 0;
  rec.session_id  = sessionId;
  rec.device_time = unixTime;
  rec.req_seq     = seq;
  rec.checksum    = calcChecksum(&rec);

  preferences.begin("locker", false);
  uint16_t head = preferences.getUShort("log_head", 0);
  uint16_t tail = preferences.getUShort("log_tail", 0);

  char key[12];
  snprintf(key, sizeof(key), "log_%03u", tail);
  preferences.putBytes(key, &rec, sizeof(ban_ghi_t));

  uint16_t nextTail = (tail + 1) % 200;
  if (nextTail == head) {
    head = (head + 1) % 200;
    preferences.putUShort("log_head", head);
  }
  preferences.putUShort("log_tail", nextTail);
  preferences.end();
}

// ==============================================================================
// 5. MODULE PHẦN CỨNG: KHÓA ĐIỆN LY-03, CẢM BIẾN CÓ ĐỒ (IR), REED SWITCH (MC-38)
// ==============================================================================
bool checkHasItem(int compartment) {
  int pin = (compartment == 1) ? IR_SENSOR_COMP_1 : IR_SENSOR_COMP_2;
  int val = digitalRead(pin);
  return (val == IR_DETECTED_LEVEL);
}

// Đọc Reed Switch MC-38 (tự động nhận diện dù dây thứ 2 nối vào GND hay 3.3V)
bool readRawDoorClosed(int pin) {
  pinMode(pin, INPUT_PULLUP);
  delayMicroseconds(80);
  int vUp = digitalRead(pin);

  pinMode(pin, INPUT_PULLDOWN);
  delayMicroseconds(80);
  int vDown = digitalRead(pin);

  pinMode(pin, INPUT_PULLUP);
  return (vUp == vDown);
}

bool checkDoorClosed(int compartment) {
  int pin = (compartment == 1) ? DOOR_PIN_COMP_1 : DOOR_PIN_COMP_2;
  bool s1 = readRawDoorClosed(pin);
  delay(20);
  bool s2 = readRawDoorClosed(pin);
  return (s1 == s2) ? s1 : s2;
}

void setupHardware() {
  pinMode(LOCK_PIN_COMP_1, OUTPUT);
  pinMode(LOCK_PIN_COMP_2, OUTPUT);
  digitalWrite(LOCK_PIN_COMP_1, RELAY_INACTIVE_LEVEL);
  digitalWrite(LOCK_PIN_COMP_2, RELAY_INACTIVE_LEVEL);

  pinMode(IR_SENSOR_COMP_1, INPUT_PULLUP);
  pinMode(IR_SENSOR_COMP_2, INPUT_PULLUP);

  pinMode(DOOR_PIN_COMP_1, INPUT_PULLUP);
  pinMode(DOOR_PIN_COMP_2, INPUT_PULLUP);

#if ENABLE_BUZZER
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);
#endif

  for (int c = 1; c <= 2; c++) {
    lastDoorClosed[c] = checkDoorClosed(c);
    lastHasItem[c]    = checkHasItem(c);
  }
}

// Bất biến I4 (Bảng II trong Báo cáo):
// command_id lặp không tạo xung relay thứ hai (lưu bền vững trong NVS qua các lần reset).
bool isDuplicateCommandId(uint32_t cmdId) {
  if (cmdId == 0) return false;
  preferences.begin("locker", true);
  uint32_t lastCmd = preferences.getUInt("last_cmd_id", 0);
  preferences.end();
  return (cmdId == lastCmd);
}

void recordExecutedCommandId(uint32_t cmdId) {
  if (cmdId == 0) return;
  preferences.begin("locker", false);
  preferences.putUInt("last_cmd_id", cmdId);
  preferences.end();
}

// Cấp điện 12V trong khoảng ngắn (unlockMs = 800ms) để chốt LY-03 thụt vào mở cửa,
// sau đó tự động ngắt điện ngay để lò xo đẩy chốt ra sẵn sàng khóa lại khi đóng cửa.
// Tuân thủ Bất biến I4: Kiểm tra command_id chống kích xung relay lặp lần thứ hai.
bool triggerUnlock(int compartment, unsigned int unlockMs, uint32_t commandId = 0) {
  if (compartment != 1 && compartment != 2) return false;

  if (commandId > 0 && isDuplicateCommandId(commandId)) {
    Serial.printf("[INVARIANT I4] Tu choi xung relay thu 2 cho command_id=%u (chong lap an toan)\n", commandId);
    return false;
  }
  if (commandId > 0) {
    recordExecutedCommandId(commandId);
  }

  int pin = (compartment == 1) ? LOCK_PIN_COMP_1 : LOCK_PIN_COMP_2;
  if (unlockMs < 300) unlockMs = DEFAULT_UNLOCK_MS;
  if (unlockMs > MAX_UNLOCK_MS) unlockMs = MAX_UNLOCK_MS;

  Serial.printf("[LOCK LY-03] Mo khoa Ngan %d (%u ms, cmd_id=%u)\n", compartment, unlockMs, commandId);
  digitalWrite(pin, RELAY_ACTIVE_LEVEL);
  delay(unlockMs);
  digitalWrite(pin, RELAY_INACTIVE_LEVEL);
  Serial.printf("[LOCK LY-03] Da ngat dien Ngan %d (chot tu tho ra nho lo xo)\n", compartment);
  return true;
}

// Đọc nhanh xem có thẻ RFID đang đặt trên đầu đọc RC522 hay không (dùng khi quẹt thẻ gộp phí)
bool pollRfidUid(char* outUid) {
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) {
    return false;
  }
  if (rfid.uid.size != 4) {
    rfid.PICC_HaltA();
    rfid.PCD_StopCrypto1();
    return false;
  }
  snprintf(outUid, 9, "%02X%02X%02X%02X",
           rfid.uid.uidByte[0], rfid.uid.uidByte[1],
           rfid.uid.uidByte[2], rfid.uid.uidByte[3]);
  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
  return true;
}

// ==============================================================================
// 6. MODULE GIAO TIẾP HTTP API VỚI BACKEND (TỰ ĐỘNG TÌM IP MÁY TÍNH TRÊN HOTSPOT)
// ==============================================================================
String activeBackendBaseUrl = BACKEND_BASE_URL;

// Nếu IP cấu hình trả về lỗi -1 (do Hotspot đổi IP máy tính hoặc điền nhầm IP của chính ESP32),
// ESP32 tự động dò nhanh các IP trong cùng dải mạng (cổng 9000 và 8000) để tìm máy tính chạy Backend!
bool autoDiscoverBackendOnSubnet() {
  if (WiFi.status() != WL_CONNECTED) return false;
  IPAddress myIp = WiFi.localIP();
  const int ports[2] = {9000, 8000};

  Serial.println("[AUTO-DISCOVER] Dang tim IP may tinh chay Backend trong mang...");
  for (int p = 0; p < 2; p++) {
    int port = ports[p];
    for (int host = 2; host <= 14; host++) {
      if (host == myIp[3]) continue; // Bỏ qua IP của chính ESP32
      IPAddress candidate(myIp[0], myIp[1], myIp[2], host);
      WiFiClient testClient;
      if (testClient.connect(candidate, port, 250)) {
        testClient.stop();
        char newBase[96];
        snprintf(newBase, sizeof(newBase), "http://%d.%d.%d.%d:%d/api/v1",
                 candidate[0], candidate[1], candidate[2], candidate[3], port);
        activeBackendBaseUrl = String(newBase);
        Serial.printf("[AUTO-DISCOVER] Tim thay Backend tai: %s\n", activeBackendBaseUrl.c_str());
        return true;
      }
    }
  }
  return false;
}

String postHttp(const char* endpoint, const String& jsonPayload) {
  if (WiFi.status() != WL_CONNECTED) return "";

  HTTPClient http;
  char url[128];
  snprintf(url, sizeof(url), "%s%s", activeBackendBaseUrl.c_str(), endpoint);

  http.begin(url);
  http.setTimeout(5000);
  http.addHeader("Content-Type", "application/json");

  char authHeader[64];
  snprintf(authHeader, sizeof(authHeader), "Device %s", DEVICE_TOKEN);
  http.addHeader("Authorization", authHeader);

  int httpCode = http.POST(jsonPayload);
  if (httpCode < 0) {
    http.end();
    if (autoDiscoverBackendOnSubnet()) {
      snprintf(url, sizeof(url), "%s%s", activeBackendBaseUrl.c_str(), endpoint);
      http.begin(url);
      http.setTimeout(5000);
      http.addHeader("Content-Type", "application/json");
      http.addHeader("Authorization", authHeader);
      httpCode = http.POST(jsonPayload);
    }
  }
  String response = "";

  if (httpCode > 0 && httpCode < 500) {
    response = http.getString();
    if (response.length() <= 2048) {
      Serial.printf("[HTTP POST %s] %d -> %s\n", endpoint, httpCode, response.c_str());
    } else {
      response = "";
    }
  } else {
    Serial.printf("[HTTP POST %s] Loi: %d\n", endpoint, httpCode);
  }

  http.end();
  return response;
}

String getHttp(const char* endpointWithQuery) {
  if (WiFi.status() != WL_CONNECTED) return "";

  HTTPClient http;
  char url[128];
  snprintf(url, sizeof(url), "%s%s", activeBackendBaseUrl.c_str(), endpointWithQuery);

  http.begin(url);
  http.setTimeout(5000);
  char authHeader[64];
  snprintf(authHeader, sizeof(authHeader), "Device %s", DEVICE_TOKEN);
  http.addHeader("Authorization", authHeader);

  int httpCode = http.GET();
  if (httpCode < 0) {
    http.end();
    if (autoDiscoverBackendOnSubnet()) {
      snprintf(url, sizeof(url), "%s%s", activeBackendBaseUrl.c_str(), endpointWithQuery);
      http.begin(url);
      http.setTimeout(5000);
      http.addHeader("Authorization", authHeader);
      httpCode = http.GET();
    }
  }
  String response = "";

  if (httpCode > 0 && httpCode < 500) {
    response = http.getString();
    if (response.length() <= 2048) {
      Serial.printf("[HTTP GET %s] %d -> %s\n", endpointWithQuery, httpCode, response.c_str());
    } else {
      response = "";
    }
  }

  http.end();
  return response;
}

void flushOfflineEvents() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (getPendingLogCount() == 0) return;

  preferences.begin("locker", false);
  uint16_t head = preferences.getUShort("log_head", 0);
  uint16_t tail = preferences.getUShort("log_tail", 0);

  StaticJsonDocument<4096> batchDoc;
  batchDoc["device_id"] = DEVICE_ID;
  JsonArray arr = batchDoc.createNestedArray("events");

  uint16_t count = 0;
  uint16_t cursor = head;
  while (cursor != tail && count < 20) {
    char key[12];
    snprintf(key, sizeof(key), "log_%03u", cursor);
    ban_ghi_t rec;
    size_t len = preferences.getBytes(key, &rec, sizeof(ban_ghi_t));
    if (len == sizeof(ban_ghi_t) && calcChecksum(&rec) == rec.checksum) {
      JsonObject ev = arr.createNestedObject();
      char reqId[24];
      char devTime[32];
      formatRequestId(rec.req_seq, reqId, sizeof(reqId));
      formatUnixToIso8601(rec.device_time, devTime, sizeof(devTime));

      ev["device_id"]        = DEVICE_ID;
      ev["request_id"]       = reqId;
      ev["device_time"]      = devTime;
      ev["event_type"]       = codeToEventType(rec.event_type);
      ev["session_id"]       = rec.session_id;
      ev["compartment"]      = rec.compartment;
      ev["has_item"]         = (rec.flags & 0x01) != 0;
      ev["firmware_version"] = (rec.event_type == 7) ? FIRMWARE_VERSION : "";
      count++;
    }
    cursor = (cursor + 1) % 200;
  }

  if (count == 0) {
    preferences.putUShort("log_head", cursor);
    preferences.end();
    return;
  }

  String body;
  serializeJson(batchDoc, body);
  preferences.end();

  String resp = postHttp("/events/batch", body);
  if (resp.length() == 0) return;

  StaticJsonDocument<2048> respDoc;
  if (deserializeJson(respDoc, resp) == DeserializationError::Ok && (respDoc["success"] | false)) {
    preferences.begin("locker", false);
    preferences.putUShort("log_head", cursor);
    preferences.end();
  }
}

bool sendHardwareEvent(const char* eventType, uint32_t sessionId, uint8_t compartment, bool hasItem, const char* firmwareVer = "") {
  uint32_t seq = nextSeqNumber();
  uint32_t unixTime = getCurrentUnixTime();
  char reqId[24];
  char devTime[32];
  formatRequestId(seq, reqId, sizeof(reqId));
  getDeviceTime(devTime, sizeof(devTime));

  StaticJsonDocument<256> doc;
  doc["device_id"]        = DEVICE_ID;
  doc["request_id"]       = reqId;
  doc["device_time"]      = devTime;
  doc["event_type"]       = eventType;
  doc["session_id"]       = sessionId;
  doc["compartment"]      = compartment;
  doc["has_item"]         = hasItem;
  doc["firmware_version"] = firmwareVer;

  String body;
  serializeJson(doc, body);

  String resp = postHttp("/events", body);
  if (resp.length() == 0) {
    bool doorClosed = (compartment >= 1 && compartment <= 2) ? checkDoorClosed(compartment) : true;
    saveOfflineEvent(eventTypeToCode(eventType), compartment, hasItem, doorClosed, sessionId, unixTime, seq);
    return false;
  }

  StaticJsonDocument<512> respDoc;
  if (deserializeJson(respDoc, resp) != DeserializationError::Ok) return false;
  return respDoc["success"] | false;
}

void sendCommandAck(int commandId, const char* result) {
  char reqId[24];
  char devTime[32];
  getNextRequestId(reqId, sizeof(reqId));
  getDeviceTime(devTime, sizeof(devTime));

  StaticJsonDocument<256> doc;
  doc["device_id"]   = DEVICE_ID;
  doc["request_id"]  = reqId;
  doc["device_time"] = devTime;
  doc["result"]      = result;

  String body;
  serializeJson(doc, body);

  char endpoint[64];
  snprintf(endpoint, sizeof(endpoint), "/commands/%d/ack", commandId);
  postHttp(endpoint, body);
}

// ==============================================================================
// 7. QUY TRÌNH GỬI ĐỒ & LẤY ĐỒ CHUẨN THEO ĐỀ TÀI
// ==============================================================================
// Quy trình GỬI ĐỒ (DEPOSIT):
// 1. Mở khóa ngăn trống -> Báo DOOR_OPENED
// 2. Người dùng để đồ -> Cảm biến hồng ngoại xác nhận CÓ ĐỒ (ITEM_IN)
// 3. Người dùng đóng cửa (MC-38 đóng, hoặc tự động khóa sau 6s khi đã xác nhận có đồ)
// 4. Báo DOOR_CLOSED (has_item = true) -> Bắt đầu tính thời gian gửi đồ!
void runDepositFlow(int compartment, uint32_t sessionId, unsigned int unlockMs, unsigned int doorTimeoutSec, uint32_t commandId = 0) {
  activeSessionId[compartment] = sessionId;

  char title[24];
  snprintf(title, sizeof(title), "GUI DO - NGAN SO %d", compartment);
  showStepScreen(title, "1. Dang mo khoa...", "Chot LY-03 thut vao", "Moi mo cua bo do!");

  // Kích xung 12V mở khóa LY-03 theo command_id duy nhất (Bất biến I4) rồi ngắt điện ngay
  triggerUnlock(compartment, unlockMs, commandId);

  // Báo cửa mở lên Backend (chỉ đọc cảm biến đúng của ngăn đang thao tác)
  bool itemNow = checkHasItem(compartment);
  lastDoorClosed[compartment] = false;
  lastHasItem[compartment]    = itemNow;
  sendHardwareEvent("DOOR_OPENED", sessionId, compartment, itemNow);

  unsigned long startTime     = millis();
  unsigned long itemPutMillis = itemNow ? millis() : 0;
  bool doorWasOpenedByReed    = !checkDoorClosed(compartment);

  while ((millis() - startTime) < (unsigned long)doorTimeoutSec * 1000) {
    bool curItem = checkHasItem(compartment);
    bool curDoor = checkDoorClosed(compartment);

    if (!curDoor) {
      doorWasOpenedByReed = true;
    }

    // Cập nhật khi cảm biến hồng ngoại phát hiện người dùng bỏ đồ vào / lấy ra
    if (curItem != lastHasItem[compartment]) {
      lastHasItem[compartment] = curItem;
      sendHardwareEvent(curItem ? "ITEM_IN" : "ITEM_OUT", sessionId, compartment, curItem);
      if (curItem) {
        itemPutMillis = millis();
      } else {
        itemPutMillis = 0;
      }
    }

    if (!curItem) {
      int remain = doorTimeoutSec - (int)((millis() - startTime) / 1000);
      char line3[24];
      snprintf(line3, sizeof(line3), "Cho bo do... (%ds)", remain > 0 ? remain : 0);
      showStepScreen(title, "2. Moi de do vao tu", "Cam bien: CHUA CO DO", line3);
    } else {
      // Đã xác nhận có đồ trong ngăn!
      // Nếu người dùng đã mở và đóng cửa MC-38, hoặc sau 4s xác nhận có đồ ổn định -> Chốt khóa tủ!
      unsigned long heldSec = (millis() - itemPutMillis) / 1000;
      if ((doorWasOpenedByReed && curDoor && heldSec >= 1) || (heldSec >= 4)) {
        break;
      }
      char line3[24];
      snprintf(line3, sizeof(line3), "Dong cua (tu khoa %lus)", 4 - heldSec);
      showStepScreen(title, "2. XAC NHAN CO DO!", "3. Moi dong cua lai", line3);
    }

    delay(150);
  }

  bool finalHasItem = checkHasItem(compartment);
  lastDoorClosed[compartment] = checkDoorClosed(compartment);
  lastHasItem[compartment]    = finalHasItem;

  // Chốt sự kiện đóng & khóa tủ lên Backend
  sendHardwareEvent("DOOR_CLOSED", sessionId, compartment, finalHasItem);

  if (finalHasItem) {
    compStatus[compartment] = "OCCUPIED";
    showStepScreen(title, "DA DONG & KHOA TU!", "Cam bien: CO DO", "Bat dau tinh gio!");
  } else {
    activeSessionId[compartment] = 0;
    compStatus[compartment]      = "FREE";
    showStepScreen(title, "Khong co do!", "Da huy phien gui", "Ngan tro ve TRONG");
  }
  delay(2500);
}

// Quy trình LẤY ĐỒ (SAU KHI ĐÃ XÁC NHẬN THANH TOÁN QR HOẶC TIỀN MẶT):
void runPickupFlow(int compartment, uint32_t sessionId, int durationMin, int fee, unsigned int unlockMs, unsigned int doorTimeoutSec, uint32_t commandId = 0) {
  char title[24];
  snprintf(title, sizeof(title), "LAY DO - NGAN SO %d", compartment);

  char feeLine[24];
  snprintf(feeLine, sizeof(feeLine), "TG: %dp | Phi: %dd", durationMin, fee);
  showStepScreen(title, feeLine, "Da xac nhan thanh toan", "Dang mo khoa lay do...");

  // Kích xung 12V mở khóa LY-03 theo command_id duy nhất (Bất biến I4) rồi ngắt điện ngay
  triggerUnlock(compartment, unlockMs, commandId);

  bool itemNow = checkHasItem(compartment);
  lastDoorClosed[compartment] = false;
  lastHasItem[compartment]    = itemNow;
  sendHardwareEvent("DOOR_OPENED", sessionId, compartment, itemNow);

  unsigned long startTime       = millis();
  unsigned long itemTakenMillis = !itemNow ? millis() : 0;
  bool doorWasOpenedByReed      = !checkDoorClosed(compartment);

  while ((millis() - startTime) < (unsigned long)doorTimeoutSec * 1000) {
    bool curItem = checkHasItem(compartment);
    bool curDoor = checkDoorClosed(compartment);

    if (!curDoor) {
      doorWasOpenedByReed = true;
    }

    if (curItem != lastHasItem[compartment]) {
      lastHasItem[compartment] = curItem;
      sendHardwareEvent(curItem ? "ITEM_IN" : "ITEM_OUT", sessionId, compartment, curItem);
      if (!curItem) {
        itemTakenMillis = millis();
      } else {
        itemTakenMillis = 0;
      }
    }

    if (curItem) {
      showStepScreen(title, feeLine, "Moi lay do ra ngoai", "Sau do dong cua tu");
    } else {
      unsigned long emptySec = (millis() - itemTakenMillis) / 1000;
      if ((doorWasOpenedByReed && curDoor && emptySec >= 1) || (emptySec >= 3)) {
        break;
      }
      char line3[24];
      snprintf(line3, sizeof(line3), "Dong cua (%lus)...", 3 - emptySec);
      showStepScreen(title, feeLine, "DA LAY DO RA!", line3);
    }

    delay(150);
  }

  bool finalHasItem = checkHasItem(compartment);
  lastDoorClosed[compartment] = checkDoorClosed(compartment);
  lastHasItem[compartment]    = finalHasItem;

  sendHardwareEvent("DOOR_CLOSED", sessionId, compartment, finalHasItem);

  if (!finalHasItem) {
    activeSessionId[compartment] = 0;
    compStatus[compartment]      = "FREE";
    showStepScreen(title, "DA LAY DO XONG!", feeLine, "Cam on quy khach!");
  } else {
    showStepScreen(title, "Van con do trong tu", "Quet lai the de lay!", "");
  }
  delay(2500);
}

// Xử lý lệnh mở ngăn từ xa trên Web Dashboard (Tuân thủ Bất biến I4: command_id lặp không tạo xung thứ 2)
void executePendingCommands(JsonArray commands) {
  for (JsonObject cmd : commands) {
    uint32_t cmdId = cmd["command_id"] | 0;
    int comp       = cmd["compartment"] | 0;
    int unlockMs   = cmd["unlock_ms"] | DEFAULT_UNLOCK_MS;
    if (cmdId <= 0 || (comp != 1 && comp != 2)) continue;

    Serial.printf("[ADMIN COMMAND] Mo thu cong ngan %d (cmd_id=%u)\n", comp, cmdId);
    if (isDuplicateCommandId(cmdId)) {
      Serial.printf("[INVARIANT I4] Bo qua xung relay lap cho cmd_id=%u, chi gui lai ACK\n", cmdId);
      sendCommandAck(cmdId, "DONE");
      continue;
    }
    sendCommandAck(cmdId, "DONE");
    runPickupFlow(comp, activeSessionId[comp], 0, 0, unlockMs, DEFAULT_DOOR_TIMEOUT_SEC, cmdId);
    showIdleStatus();
  }
}

void sendBootEvent() {
  Serial.println("[SYSTEM] Gui su kien BOOT...");
  sendHardwareEvent("BOOT", 0, 0, false, FIRMWARE_VERSION);
}

void syncWithBackend() {
  flushOfflineEvents();

  char endpoint[64];
  snprintf(endpoint, sizeof(endpoint), "/sync?device_id=%s", DEVICE_ID);
  String resp = getHttp(endpoint);
  if (resp.length() == 0) return;

  StaticJsonDocument<1024> doc;
  if (deserializeJson(doc, resp) != DeserializationError::Ok) return;
  if (!(doc["success"] | false)) return;

  JsonObject data = doc["data"];
  JsonArray comps = data["compartments"];
  for (JsonObject c : comps) {
    int num             = c["number"] | 0;
    const char* st      = c["status"] | "FREE";
    bool srvDoorClosed  = c["door_closed"] | true;
    uint32_t srvSession = c["session_id"] | 0;

    if (num >= 1 && num <= 2) {
      activeSessionId[num] = srvSession;
      compStatus[num]      = String(st);
      bool hwDoorClosed    = checkDoorClosed(num);
      bool hwHasItem       = checkHasItem(num);
      lastDoorClosed[num]  = hwDoorClosed;
      lastHasItem[num]     = hwHasItem;

      if (!SIMULATE_DOOR_SENSORS && (srvDoorClosed != hwDoorClosed)) {
        sendHardwareEvent(hwDoorClosed ? "DOOR_CLOSED" : "DOOR_OPENED", srvSession, num, hwHasItem);
      }
    }
  }

  JsonArray commands = data["pending_commands"];
  executePendingCommands(commands);
}

void sendHeartbeat() {
  if (WiFi.status() != WL_CONNECTED) {
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    return;
  }

  flushOfflineEvents();

  StaticJsonDocument<256> doc;
  doc["device_id"]     = DEVICE_ID;
  doc["uptime_sec"]    = millis() / 1000;
  doc["rssi"]          = WiFi.RSSI();
  doc["free_heap"]     = ESP.getFreeHeap();
  doc["pending_count"] = getPendingLogCount();

  String body;
  serializeJson(doc, body);

  String resp = postHttp("/heartbeat", body);
  if (resp.length() == 0) return;

  StaticJsonDocument<512> respDoc;
  if (deserializeJson(respDoc, resp) == DeserializationError::Ok && (respDoc["success"] | false)) {
    JsonArray commands = respDoc["data"]["pending_commands"];
    executePendingCommands(commands);
  }
}

void monitorSensors() {
  if (SIMULATE_DOOR_SENSORS) return;

  for (int c = 1; c <= 2; c++) {
    bool nowDoorClosed = checkDoorClosed(c);
    bool nowHasItem    = checkHasItem(c);

    if (nowDoorClosed != lastDoorClosed[c]) {
      lastDoorClosed[c] = nowDoorClosed;
      showIdleStatus();
      sendHardwareEvent(nowDoorClosed ? "DOOR_CLOSED" : "DOOR_OPENED", activeSessionId[c], c, nowHasItem);
      showIdleStatus();
    }

    if (nowHasItem != lastHasItem[c]) {
      lastHasItem[c] = nowHasItem;
      showIdleStatus();
      sendHardwareEvent(nowHasItem ? "ITEM_IN" : "ITEM_OUT", activeSessionId[c], c, nowHasItem);
      showIdleStatus();
    }
  }
}

// ==============================================================================
// 8. XỬ LÝ QUÉT THẺ RFID (POST /scan)
// ==============================================================================
void processCardScan(const char* cardUid) {
  Serial.printf("\n================ QUET THE: %s ================\n", cardUid);
  showStepScreen("DANG XAC THUC THE", "Ma the RFID:", cardUid, "Ket noi he thong...");

  char reqId[24];
  char devTime[32];
  getNextRequestId(reqId, sizeof(reqId));
  getDeviceTime(devTime, sizeof(devTime));

  StaticJsonDocument<256> reqDoc;
  reqDoc["device_id"]   = DEVICE_ID;
  reqDoc["card_uid"]    = cardUid;
  reqDoc["request_id"]  = reqId;
  reqDoc["device_time"] = devTime;

  String body;
  serializeJson(reqDoc, body);

  String resp = postHttp("/scan", body);
  if (resp.length() == 0) {
    showStepScreen("LOI KET NOI", "Khong goi duoc API", "Kiem tra Wi-Fi/IP", "");
    delay(2000);
    return;
  }

  StaticJsonDocument<768> doc;
  if (deserializeJson(doc, resp) != DeserializationError::Ok) {
    showStepScreen("LOI DU LIEU", "Phan hoi JSON loi", "", "");
    delay(2000);
    return;
  }

  bool success = doc["success"] | false;
  if (!success) {
    const char* errCode = doc["error_code"] | "UNKNOWN";
    const char* errMsg  = doc["message"] | "Loi thao tac";
    Serial.printf("[SCAN ERROR] %s: %s\n", errCode, errMsg);

    if (strcmp(errCode, "TOO_SOON") == 0) {
      showStepScreen("THONG BAO", "Khoa vua mo xong", "Vui long doi 3 giay", "roi quet lai the!");
    } else if (strcmp(errCode, "NO_FREE_COMPARTMENT") == 0) {
      showStepScreen("HET NGAN TRONG", "Ca 2 ngan deu bận", "Vui long quay lai", "sau!");
    } else if (strcmp(errCode, "CARD_BLOCKED") == 0) {
      showStepScreen("THE BI KHOA", cardUid, "Lien he quan tri", "vien!");
    } else {
      showStepScreen("THONG BAO", errMsg, cardUid, "");
    }
    delay(2500);
    return;
  }

  JsonObject data         = doc["data"];
  const char* action      = data["action"] | "";
  uint32_t sessionId      = data["session_id"] | 0;
  uint32_t commandId      = data["command_id"] | 0;
  int compartment         = data["compartment"] | 0;
  unsigned int unlockMs   = data["unlock_ms"] | DEFAULT_UNLOCK_MS;
  unsigned int timeoutSec = data["timeout_sec"] | DEFAULT_DOOR_TIMEOUT_SEC;
  int durationMin         = data["duration_min"] | 0;
  int fee                 = data["fee"] | 0;

  // 1. GỬI ĐỒ (STORED): Xác minh chủ thể (source, external_id) -> Cấp ngăn -> Mở khóa theo command_id -> MC-38 & IR
  if (strcmp(action, "DEPOSIT") == 0) {
    runDepositFlow(compartment, sessionId, unlockMs, timeoutSec, commandId);
  }
  // 2. LẤY ĐỒ ĐÃ THANH TOÁN HOẶC MIỄN PHÍ (PICKUP):
  else if (strcmp(action, "PICKUP") == 0) {
    unsigned int openMs   = (unlockMs >= 300) ? unlockMs : DEFAULT_UNLOCK_MS;
    unsigned int openTout = (timeoutSec > 0) ? timeoutSec : DEFAULT_DOOR_TIMEOUT_SEC;
    runPickupFlow(compartment, sessionId, durationMin, fee, openMs, openTout, commandId);
  }
  // 3. KẾT HỢP THANH TOÁN CHUYỂN KHOẢN QR & TIỀN MẶT (PAYMENT):
  // - Chuyển khoản: Vẽ mã QR 25x25 (2x2px = 50x50px) trực tiếp lên màn GME12864-49 để khách quét bằng điện thoại
  // - Tiền mặt: Admin bấm vào Chi tiết phiên trên Web Dashboard -> "Xác nhận thu Tiền mặt"
  // Khi 1 trong 2 cách hoàn tất, /payment/check trả về paid=true -> Mở khóa tủ ngay!
  else if (strcmp(action, "PAYMENT") == 0) {
    const char* qrUrl = data["qr"] | "";
    int payTimeoutSec = data["pay_timeout_sec"] | 120;

    Serial.printf("[PAYMENT] Ngan %d | Phi: %d VND | QR: %s\n", compartment, fee, qrUrl);
    showQrPaymentScreen(compartment, fee, qrUrl, payTimeoutSec);

    unsigned long payStart = millis();
    unsigned long lastPoll = 0;
    unsigned long lastTick = 0;
    bool paidSuccess = false;

    while ((millis() - payStart) < (unsigned long)payTimeoutSec * 1000) {
      int remainSec = payTimeoutSec - (int)((millis() - payStart) / 1000);

      // Cập nhật bộ đếm giây trên màn hình QR mỗi 1 giây
      if (millis() - lastTick >= 1000) {
        lastTick = millis();
        showQrPaymentScreen(compartment, fee, qrUrl, remainSec);
      }

      // Kiểm tra trạng thái thanh toán (cả Tiền mặt từ Admin Dashboard lẫn Chuyển khoản từ trang QR) mỗi 2 giây
      if (millis() - lastPoll >= PAYMENT_POLL_MS) {
        lastPoll = millis();

        char chkReqId[24];
        char chkTime[32];
        getNextRequestId(chkReqId, sizeof(chkReqId));
        getDeviceTime(chkTime, sizeof(chkTime));

        StaticJsonDocument<256> chkDoc;
        chkDoc["device_id"]   = DEVICE_ID;
        chkDoc["request_id"]  = chkReqId;
        chkDoc["device_time"] = chkTime;
        chkDoc["session_id"]  = sessionId;

        String chkBody;
        serializeJson(chkDoc, chkBody);

        String chkResp = postHttp("/payment/check", chkBody);
        if (chkResp.length() > 0) {
          StaticJsonDocument<512> chkResDoc;
          if (deserializeJson(chkResDoc, chkResp) == DeserializationError::Ok && (chkResDoc["success"] | false)) {
            if (chkResDoc["data"]["paid"] | false) {
              paidSuccess = true;
              int openComp          = chkResDoc["data"]["compartment"] | compartment;
              unsigned int openMs   = chkResDoc["data"]["unlock_ms"] | DEFAULT_UNLOCK_MS;
              unsigned int openTout = chkResDoc["data"]["timeout_sec"] | DEFAULT_DOOR_TIMEOUT_SEC;

              showStepScreen("DA THANH TOAN!", "Xac nhan thanh cong", "Dang mo khoa tu...", "Moi lay do ra!");
              delay(700);
              runPickupFlow(openComp, sessionId, durationMin, fee, openMs, openTout, commandId);
              break;
            }
          }
        }
      }
      delay(100);
    }

    if (!paidSuccess) {
      showStepScreen("HET GIO THANH TOAN", "Phien van duoc giu", "Quet lai the de mo", "");
      delay(2500);
    }
  }
}

// ==============================================================================
// 9. SETUP & LOOP
// ==============================================================================
void setup() {
  Serial.begin(115200);
  delay(800);
  Serial.println("\n==================================================");
  Serial.println("   HE THONG TU GUI DO THONG MINH IoT (2 NGAN)     ");
  Serial.println("==================================================");

  displayInit();
  setupHardware();

  SPI.begin(RFID_SCK_PIN, RFID_MISO_PIN, RFID_MOSI_PIN, RFID_SS_PIN);
  rfid.PCD_Init();

  showStepScreen("KET NOI WI-FI", "Dang ket noi mang:", WIFI_SSID, "Vui long cho...");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  int wifiRetry = 0;
  while (WiFi.status() != WL_CONNECTED && wifiRetry < 30) {
    delay(500);
    Serial.print(".");
    wifiRetry++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    showStepScreen("WI-FI THANH CONG", "IP ESP32:", WiFi.localIP().toString().c_str(), "Dang dong bo Server");
  } else {
    showStepScreen("LOI WI-FI", "Khong ket noi duoc", WIFI_SSID, "Chay che do Offline");
  }
  delay(1200);

  setupTime();
  sendBootEvent();
  syncWithBackend();

  showIdleStatus();
}

void loop() {
  if (millis() - lastHeartbeatMillis >= HEARTBEAT_INTERVAL) {
    lastHeartbeatMillis = millis();
    sendHeartbeat();
  }

  if (millis() - lastSensorPollMillis >= SENSOR_POLL_INTERVAL_MS) {
    lastSensorPollMillis = millis();
    monitorSensors();
  }

  char cardUid[9];
  if (!pollRfidUid(cardUid)) {
    delay(30);
    return;
  }

  if (millis() - lastCardScanMillis < CARD_SCAN_COOLDOWN_MS) {
    return;
  }
  lastCardScanMillis = millis();

  processCardScan(cardUid);
  showIdleStatus();
}
