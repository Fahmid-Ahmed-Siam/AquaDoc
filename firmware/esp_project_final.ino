#include <Wire.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <time.h>
#include <math.h>
#include "driver/gpio.h"
#include "esp_rom_gpio.h"

// =========================================================================
// AquaDoc ESP32-CAM Firmware (HW-297) — Do NOT commit Wi-Fi/DB secrets publicly
// =========================================================================
#define UNO_RX_PIN   13   // Receives from Arduino Uno D11 (via 1k/2k divider)
#define I2C_SDA_PIN  14   // BH1750 SDA
#define I2C_SCL_PIN  15   // BH1750 SCL
#define BH1750_ADDR  0x23 // BH1750 ADD pin -> GND

const char* WIFI_SSID       = "ShahirAiub";
const char* WIFI_PASS       = "futa0007";
const char* FIREBASE_HOST   = "https://aquadoc-2f138-default-rtdb.asia-southeast1.firebasedatabase.app";
const char* POND_PATH       = "/ponds/pond_1";

const unsigned long UPLOAD_INTERVAL_MS = 5000;

bool bh1750Ready = false;
String unoLine = "";
String latestUnoJson = "";
unsigned long lastUploadMs = 0;
unsigned long totalUnoBytes = 0;

// Trained Edge Virtual DO Ridge coefficients (exported from models/edge_do_coefs.json)
const float EDGE_INTERCEPT = -17.166209f;
const float EDGE_W_TEMP    = -0.347605f;
const float EDGE_W_PH      =  4.756855f;
const float EDGE_W_EC      = -0.006505f;
const float EDGE_W_NTU     =  0.000404f;
const float EDGE_W_HSIN    = -0.392231f;
const float EDGE_W_HCOS    =  0.584654f;

bool initBH1750() {
  Wire.beginTransmission(BH1750_ADDR);
  Wire.write(0x01); // Power ON
  if (Wire.endTransmission() != 0) return false;

  delay(10);
  Wire.beginTransmission(BH1750_ADDR);
  Wire.write(0x10); // Continuous High-Res Mode (1 lux)
  return (Wire.endTransmission() == 0);
}

float readBH1750Lux() {
  if (Wire.requestFrom((uint8_t)BH1750_ADDR, (uint8_t)2) != 2) {
    return -1.0f;
  }
  uint16_t raw = ((uint16_t)Wire.read() << 8) | Wire.read();
  return raw / 1.2f;
}

float extractJsonFloat(const String& json, const char* key, float fallback) {
  String pat = String("\"") + key + "\":";
  int idx = json.indexOf(pat);
  if (idx < 0) return fallback;
  int start = idx + pat.length();
  int end = json.indexOf(',', start);
  if (end < 0) end = json.indexOf('}', start);
  if (end < 0) return fallback;
  return json.substring(start, end).toFloat();
}

String getBdTimestampIso(float& outHourFrac) {
  struct tm tmInfo;
  if (!getLocalTime(&tmInfo, 50)) {
    outHourFrac = 12.0f;
    return "";
  }
  outHourFrac = tmInfo.tm_hour + (tmInfo.tm_min / 60.0f);
  char buf[32];
  snprintf(buf, sizeof(buf), "%04d-%02d-%02dT%02d:%02d:%02d+06:00",
           tmInfo.tm_year + 1900, tmInfo.tm_mon + 1, tmInfo.tm_mday,
           tmInfo.tm_hour, tmInfo.tm_min, tmInfo.tm_sec);
  return String(buf);
}

float computeEdgeVirtualDO(float tempC, float ph, float tds, float ntu, float hourFrac) {
  if (tempC <= -50.0f || ph < 2.0f || ph > 13.0f) return -1.0f;
  float ec = max(0.0f, tds * 2.0f);
  float angle = 2.0f * 3.14159265f * (hourFrac / 24.0f);
  float vdo = EDGE_INTERCEPT
            + EDGE_W_TEMP * tempC
            + EDGE_W_PH   * ph
            + EDGE_W_EC   * ec
            + EDGE_W_NTU  * max(0.0f, ntu)
            + EDGE_W_HSIN * sinf(angle)
            + EDGE_W_HCOS * cosf(angle);
  if (vdo < 0.1f) vdo = 0.1f;
  if (vdo > 16.0f) vdo = 16.0f;
  return vdo;
}

bool firebaseRequest(const char* method, const String& subpath, const String& payload) {
  if (WiFi.status() != WL_CONNECTED) return false;
  WiFiClientSecure client;
  client.setInsecure();
  HTTPClient http;
  String url = String(FIREBASE_HOST) + POND_PATH + subpath;
  if (!http.begin(client, url)) return false;
  http.addHeader("Content-Type", "application/json");
  int code = strcmp(method, "PUT") == 0 ? http.PUT(payload) : http.POST(payload);
  http.end();
  return (code >= 200 && code < 300);
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== AquaDoc ESP32-CAM Ready (JTAG Fix + Firebase Upload) ===");

  // 1. CRITICAL FIX FOR CORE 3.3.11: Detach IO13 from JTAG (MTCK) -> GPIO mode first!
  gpio_reset_pin((gpio_num_t)UNO_RX_PIN);
  esp_rom_gpio_pad_select_gpio(UNO_RX_PIN);
  pinMode(UNO_RX_PIN, INPUT);

  // Attach UART2 RX to IO13 (keep TX = -1 so IO12 strapping pin isn't touched)
  Serial2.begin(9600, SERIAL_8N1, UNO_RX_PIN, -1);
  Serial.println("[OK] UART2 listening on IO13 at 9600 baud");

  // 2. Start I2C on IO14 (SDA) & IO15 (SCL) for BH1750
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  bh1750Ready = initBH1750();
  Serial.println(bh1750Ready ? "[OK] BH1750 detected at 0x23" : "[INFO] BH1750 not detected yet");

  // 3. Connect Wi-Fi + NTP (UTC+6 Bangladesh)
  if (strlen(WIFI_SSID) > 0) {
    Serial.print("Connecting to Wi-Fi");
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - start < 12000) {
      delay(500);
      Serial.print(".");
    }
    if (WiFi.status() == WL_CONNECTED) {
      Serial.print("\n[OK] Wi-Fi IP: ");
      Serial.println(WiFi.localIP());
      configTime(6 * 3600, 0, "pool.ntp.org", "time.google.com");
    } else {
      Serial.println("\n[WARN] Wi-Fi connection timed out");
    }
  }
}

void loop() {
  // 1. Read complete JSON lines from Arduino Uno on IO13
  while (Serial2.available()) {
    char c = Serial2.read();
    totalUnoBytes++;
    if (c == '\n') {
      unoLine.trim();
      if (unoLine.startsWith("{") && unoLine.endsWith("}")) {
        latestUnoJson = unoLine;
        Serial.print("[FROM UNO] ");
        Serial.println(latestUnoJson);
      }
      unoLine = "";
    } else if (c != '\r' && unoLine.length() < 220) {
      unoLine += c;
    }
  }

  // 2. Every 5 seconds, attach BH1750 + Edge DO + Timestamp and upload to Firebase
  if (millis() - lastUploadMs >= UPLOAD_INTERVAL_MS) {
    lastUploadMs = millis();

    if (!bh1750Ready) {
      bh1750Ready = initBH1750();
    }
    float lux = bh1750Ready ? readBH1750Lux() : -1.0f;

    if (latestUnoJson.length() > 2) {
      float tempC = extractJsonFloat(latestUnoJson, "temp", -127.0f);
      float ph    = extractJsonFloat(latestUnoJson, "ph", 7.5f);
      float tds   = extractJsonFloat(latestUnoJson, "tds", 250.0f);
      float ntu   = extractJsonFloat(latestUnoJson, "ntu", 10.0f);

      float hourFrac = 12.0f;
      String tsIso = getBdTimestampIso(hourFrac);
      float edgeDo = computeEdgeVirtualDO(tempC, ph, tds, ntu, hourFrac);

      // Merge into Uno JSON object
      String payload = latestUnoJson.substring(0, latestUnoJson.length() - 1);
      payload += ",\"lux\":" + String(lux, 1);
      payload += ",\"edge_do\":" + String(edgeDo, 2);
      if (tsIso.length() > 0) {
        payload += ",\"timestamp\":\"" + tsIso + "\"";
      }
      payload += ",\"source\":\"esp32\"}";

      bool okLatest = firebaseRequest("PUT", "/latest.json", payload);
      bool okHist   = firebaseRequest("POST", "/history.json", payload);
      Serial.printf("[UPLOAD] latest=%d hist=%d | lux=%.1f edgeDO=%.2f\n", okLatest, okHist, lux, edgeDo);
    } else {
      Serial.printf("[WAITING FOR UNO] IO13 bytes=%lu | BH1750 lux=%.1f\n", totalUnoBytes, lux);
    }
  }
}
