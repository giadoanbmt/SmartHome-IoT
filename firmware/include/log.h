#pragma once
#include <Arduino.h>
// Serial log. On the ESP8266 room node the UART is handed to the SRF05 after the boot window, so every log
// call is gated by hw::logEnabled(). On the ESP32 it is always on.
namespace hw { bool logEnabled(); }
#define LOGF(...) do { if (hw::logEnabled()) Serial.printf(__VA_ARGS__); } while (0)
#define LOGLN(s) do { if (hw::logEnabled()) Serial.println(s); } while (0)
