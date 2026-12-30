#include "hardware.h"

#include <DHT.h>
#include <ESP32Servo.h>
#include <LiquidCrystal_I2C.h>
#include <Wire.h>

#include "config.h"

namespace {
DHT dht(pins::DHT, DHT11);
Servo servo;
ESP32PWM pwmR, pwmG, pwmB, pwmBuzzer;
LiquidCrystal_I2C lcd(LCD_ADDR, 16, 2);
char lcdCache[2][17] = {"", ""};
bool buzzerOn = false;

int analogAvg(uint8_t pin) {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogRead(pin);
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
  // Set safe output levels before enabling the pins to avoid a relay click at boot.
  setRelay(false);
  pinMode(pins::RELAY, OUTPUT);
  setRelay(false);
  pinMode(pins::US_TRIG, OUTPUT);
  pinMode(pins::US_ECHO, INPUT);

  analogReadResolution(12);
  analogSetPinAttenuation(pins::MQ2, ADC_11db);
  analogSetPinAttenuation(pins::LDR, ADC_11db);

  dht.begin();

  // All PWM goes through ESP32PWM so the servo and LED channels never collide.
  ESP32PWM::allocateTimer(0);
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  servo.setPeriodHertz(50);
  servo.attach(pins::SERVO, 500, 2400);
  pwmR.attachPin(pins::RGB_R, 5000, 8);
  pwmG.attachPin(pins::RGB_G, 5000, 8);
  pwmB.attachPin(pins::RGB_B, 5000, 8);
  if (BUZZER_PASSIVE) {
    pwmBuzzer.attachPin(pins::BUZZER, 2500, 8);
  } else {
    pinMode(pins::BUZZER, OUTPUT);
  }
  setBuzzer(false);

  Wire.begin(pins::LCD_SDA, pins::LCD_SCL);
  lcd.init();
  lcd.backlight();
}

bool hw::readDht(float& tempC, float& humidity) {
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (isnan(t) || isnan(h)) return false;
  tempC = t;
  humidity = h;
  return true;
}

int hw::readGasRaw() { return analogAvg(pins::MQ2); }
int hw::readLightRaw() { return analogAvg(pins::LDR); }

int hw::lightPct(int raw) {
  int pct = raw * 100 / 4095;
  return LDR_BRIGHT_IS_HIGH ? pct : 100 - pct;
}

float hw::readDistanceCm() {
  float v[3];
  int n = 0;
  for (int i = 0; i < 3; i++) {
    float d = pingOnceCm();
    if (!isnan(d) && d <= 400) v[n++] = d;
    delay(10);  // let echoes die out
  }
  if (n == 0) return NAN;
  if (n == 1) return v[0];
  if (n == 2) return (v[0] + v[1]) / 2;
  float a = v[0], b = v[1], c = v[2];  // median of 3
  return max(min(a, b), min(max(a, b), c));
}

void hw::setRelay(bool on) { digitalWrite(pins::RELAY, (on != RELAY_ACTIVE_LOW) ? HIGH : LOW); }

void hw::setBuzzer(bool on) {
  if (on == buzzerOn) return;
  buzzerOn = on;
  if (BUZZER_PASSIVE) {
    pwmBuzzer.write(on ? 128 : 0);
  } else {
    digitalWrite(pins::BUZZER, on ? HIGH : LOW);
  }
}

void hw::setRgb(RGB c, uint8_t brightnessPct) {
  brightnessPct = min<uint8_t>(brightnessPct, 100);
  pwmR.write(pwmDuty(c.r * brightnessPct / 100));
  pwmG.write(pwmDuty(c.g * brightnessPct / 100));
  pwmB.write(pwmDuty(c.b * brightnessPct / 100));
}

void hw::setServoAngle(int angle) { servo.write(constrain(angle, 0, 180)); }

void hw::lcdPrint(const char* line1, const char* line2) {
  writeLcdLine(0, line1);
  writeLcdLine(1, line2);
}

void hw::tick() {}
void hw::noteMqttConnected() {}
bool hw::logEnabled() { return true; }
bool hw::presenceReady() { return true; }
