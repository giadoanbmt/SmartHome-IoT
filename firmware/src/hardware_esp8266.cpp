// ESP8266 smart-room hardware: DHT11, MQ-2 on A0 (10-bit, scaled to 0..4095), digital light module, relay,
// RGB (analogWrite), buzzer, LCD 1602 I2C and the HY-SRF05 on TX/RX once the serial log window is over.
#include <DHT.h>
#include <LiquidCrystal_I2C.h>
#include <Wire.h>

#include "config.h"
#include "hardware.h"

namespace {
DHT dht(pins::DHT, DHT11);
LiquidCrystal_I2C lcd(LCD_ADDR, 16, 2);
char lcdCache[2][17] = {"", ""};
bool buzzerOn = false;

bool serialOn = true;          // UART owned by the log
bool echoReady = false;        // SRF05 pins configured
uint32_t serialCloseAt = SERIAL_LOG_MAX_MS;  // millis() deadline (boot ~ 0)
bool mqttSeen = false;

int analogAvg() {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogRead(A0);
  return sum / 8;
}

float pingOnceCm() {
  digitalWrite(pins::US_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(pins::US_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(pins::US_TRIG, LOW);
  unsigned long us = pulseIn(pins::US_ECHO, HIGH, 25000UL);  // ~4 m max
  if (us == 0) return NAN;
  return us / 58.0f;
}

uint32_t pwmDuty(uint8_t level) { return RGB_COMMON_ANODE ? 255 - level : level; }

void writeLcdLine(uint8_t row, const char* text) {
  char buf[17];
  snprintf(buf, sizeof buf, "%-16.16s", text);
  if (strcmp(buf, lcdCache[row]) == 0) return;
  lcd.setCursor(0, row);
  lcd.print(buf);
  strcpy(lcdCache[row], buf);
}
}  // namespace

void hw::begin() {
  setRelay(false);  // HIGH (off) before the pin becomes an output: no click at boot
  pinMode(pins::RELAY, OUTPUT);
  setRelay(false);
  digitalWrite(pins::BUZZER, BUZZER_ACTIVE_LOW ? HIGH : LOW);  // off level before driving: no chirp at boot
  pinMode(pins::BUZZER, OUTPUT);
  digitalWrite(pins::BUZZER, BUZZER_ACTIVE_LOW ? HIGH : LOW);
  pinMode(pins::LIGHT_DO, INPUT);

  analogWriteRange(255);
  analogWriteFreq(1000);
  pinMode(pins::RGB_R, OUTPUT);
  pinMode(pins::RGB_G, OUTPUT);
  pinMode(pins::RGB_B, OUTPUT);
  setRgb({0, 0, 0}, 0);

  dht.begin();
  Wire.begin(pins::LCD_SDA, pins::LCD_SCL);
  lcd.init();
  lcd.backlight();
}

void hw::noteMqttConnected() {
  if (mqttSeen) return;
  mqttSeen = true;
  if (!SERIAL_DEBUG && serialOn) {
    uint32_t t = millis() + SERIAL_LOG_AFTER_MQTT_MS;
    if ((int32_t)(t - serialCloseAt) < 0) serialCloseAt = t;
  }
}

// After the log window the UART is released and TX/RX become the SRF05 TRIG/ECHO.
void hw::tick() {
  if (SERIAL_DEBUG || !serialOn || (int32_t)(millis() - serialCloseAt) < 0) return;
  Serial.println("Serial log closed: TX/RX now drive the SRF05 (build esp8266room_debug to keep the log)");
  Serial.flush();
  Serial.end();
  serialOn = false;
  pinMode(pins::US_TRIG, OUTPUT);
  digitalWrite(pins::US_TRIG, LOW);
  pinMode(pins::US_ECHO, INPUT);
  echoReady = true;
}

bool hw::logEnabled() { return serialOn; }
bool hw::presenceReady() { return echoReady; }

bool hw::readDht(float& tempC, float& humidity) {
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (isnan(t) || isnan(h)) return false;
  tempC = t;
  humidity = h;
  return true;
}

// 10-bit ADC (0..1023) scaled to the contract's 0..4095 so thresholds and backend stay unchanged.
int hw::readGasRaw() { return analogAvg() * 4095L / 1023; }

// Digital module: majority vote over 8 samples -> 0 (dark) or 4095 (bright).
int hw::readLightRaw() {
  int high = 0;
  for (int i = 0; i < 8; i++) high += digitalRead(pins::LIGHT_DO) ? 1 : 0;
  bool doHigh = high >= 4;
  bool bright = LIGHT_DO_BRIGHT_IS_LOW ? !doHigh : doHigh;
  return bright ? 4095 : 0;
}

int hw::lightPct(int raw) { return raw >= 2048 ? 100 : 0; }

float hw::readDistanceCm() {
  if (!echoReady) return NAN;
  float v[3];
  int n = 0;
  for (int i = 0; i < 3; i++) {
    float d = pingOnceCm();
    if (!isnan(d) && d <= 400) v[n++] = d;
    delay(10);
  }
  if (n == 0) return NAN;
  if (n == 1) return v[0];
  if (n == 2) return (v[0] + v[1]) / 2;
  float a = v[0], b = v[1], c = v[2];
  return max(min(a, b), min(max(a, b), c));
}

void hw::setRelay(bool on) { digitalWrite(pins::RELAY, (on != RELAY_ACTIVE_LOW) ? HIGH : LOW); }

void hw::setBuzzer(bool on) {
  if (on == buzzerOn) return;
  buzzerOn = on;
  if (BUZZER_PASSIVE) {
    if (on) tone(pins::BUZZER, 2500);
    else { noTone(pins::BUZZER); digitalWrite(pins::BUZZER, BUZZER_ACTIVE_LOW ? HIGH : LOW); }
  } else {
    digitalWrite(pins::BUZZER, (on != BUZZER_ACTIVE_LOW) ? HIGH : LOW);
  }
}

void hw::setRgb(RGB c, uint8_t brightnessPct) {
  brightnessPct = min<uint8_t>(brightnessPct, 100);
  if (LED_3COLOR) {  // colour is already snapped (main.cpp): one LED at a time
    uint8_t lvl = 255 * brightnessPct / 100;
    bool red = c.r && !c.g, yellow = c.r && c.g, green = !c.r && c.g;
    analogWrite(pins::RGB_R, pwmDuty(red ? lvl : 0));
    analogWrite(pins::RGB_G, pwmDuty(yellow ? lvl : 0));
    analogWrite(pins::RGB_B, pwmDuty(green ? lvl : 0));
    return;
  }
  analogWrite(pins::RGB_R, pwmDuty(c.r * brightnessPct / 100));
  analogWrite(pins::RGB_G, pwmDuty(c.g * brightnessPct / 100));
  analogWrite(pins::RGB_B, pwmDuty(c.b * brightnessPct / 100));
}

void hw::setServoAngle(int) {}

void hw::lcdPrint(const char* line1, const char* line2) {
  writeLcdLine(0, line1);
  writeLcdLine(1, line2);
}
