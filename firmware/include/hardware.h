#pragma once
#include <Arduino.h>

struct RGB {
  uint8_t r, g, b;
};

// Thin wrappers over the physical sensors/actuators. No rules here.
namespace hw {
void begin();
void tick();               // housekeeping each loop (ESP8266: closes the serial log window)
void noteMqttConnected();  // ESP8266: starts the countdown to closing the serial log window
bool logEnabled();         // false once the UART belongs to the SRF05
bool presenceReady();      // distance sensor usable right now

bool readDht(float& tempC, float& humidity);  // false if the read failed
int readGasRaw();                              // 0..4095, averaged (ESP8266 10-bit ADC is scaled up)
int readLightRaw();                            // 0..4095, averaged (digital light module: 0 or 4095)
int lightPct(int raw);                         // 0 = dark, 100 = bright
float readDistanceCm();                        // median of 3 pings, NAN if no echo

void setRelay(bool on);
void setBuzzer(bool on);
void setRgb(RGB c, uint8_t brightnessPct);
void setServoAngle(int angle);                         // no-op without a door
void lcdPrint(const char* line1, const char* line2);  // only rewrites changed lines
}  // namespace hw
