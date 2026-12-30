#pragma once
#include <Arduino.h>

// Target selection: -DTARGET_ROOM=1 (env esp8266room) builds the ESP8266 bedroom node, otherwise the ESP32 home node.
#ifdef TARGET_ROOM
#include "pins_room.h"
#define DEVICE_VARIANT "room"
#define HAS_DOOR 0               // no servo/door/gate in the bedroom
#define LIGHT_DIGITAL 1          // 4-pin LM393 module: only DO is wired (the single ADC is taken by the MQ-2)
// SERIAL_DEBUG=1 keeps the serial log forever and disables the SRF05 (it shares the TX/RX pins). Env esp8266room_debug.
#ifndef SERIAL_DEBUG
#define SERIAL_DEBUG 0
#endif
#define HAS_PRESENCE (!SERIAL_DEBUG)
#else
#include "pins_esp32.h"
#define DEVICE_VARIANT "home"
#define HAS_DOOR 1
#define LIGHT_DIGITAL 0
#define HAS_PRESENCE 1
#endif

// Hardware variants: adjust to your modules
#ifdef TARGET_ROOM
constexpr bool RELAY_ACTIVE_LOW = false;    // room: the fitted relay module switches on with HIGH (clicks briefly at boot: D4 is HIGH)
#else
constexpr bool RELAY_ACTIVE_LOW = true;     // most blue 5V relay modules switch on with LOW
#endif
constexpr bool RGB_COMMON_ANODE = false;    // true if the LED's common pin goes to 3.3V
#ifdef TARGET_ROOM
constexpr bool BUZZER_ACTIVE_LOW = true;    // room: 3-pin module "low level trigger" (PNP): beeps when IO is LOW
#else
constexpr bool BUZZER_ACTIVE_LOW = false;   // home (ESP32 code ignores it): buzzer beeps on HIGH
#endif
constexpr bool BUZZER_PASSIVE = false;      // false = active buzzer (beeps on DC), true = needs a tone
constexpr bool LDR_BRIGHT_IS_HIGH = true;   // LDR on the 3.3V side of the divider
constexpr bool LIGHT_DO_BRIGHT_IS_LOW = true;  // room: LM393 module DO is usually LOW when bright (LED on); false if inverted
#ifdef TARGET_ROOM
constexpr bool LED_3COLOR = true;           // room: 3-LED module (red/yellow/green), colours snap to the nearest one
#else
constexpr bool LED_3COLOR = false;          // home: RGB LED, any colour
#endif
constexpr uint8_t LCD_ADDR = 0x27;          // some modules use 0x3F
constexpr int DOOR_CLOSED_ANGLE = 0;
constexpr int DOOR_OPEN_ANGLE = 90;

// What "yard_light" (auto light, state field name unchanged) looks like: white 100 % at the gate (home),
// a dim yellow night light in the bedroom (room, yellow LED of the 3-colour module).
#ifdef TARGET_ROOM
constexpr uint8_t YARD_LIGHT_R = 255, YARD_LIGHT_G = 255, YARD_LIGHT_B = 0, YARD_LIGHT_PCT = 15;
#else
constexpr uint8_t YARD_LIGHT_R = 255, YARD_LIGHT_G = 255, YARD_LIGHT_B = 255, YARD_LIGHT_PCT = 100;
#endif

// Timing
constexpr uint32_t GAS_WARMUP_MS = 120000;
constexpr uint32_t ANALOG_INTERVAL_MS = 200;
constexpr uint32_t DHT_INTERVAL_MS = 5000;
constexpr uint32_t DISTANCE_INTERVAL_MS = 300;
constexpr uint32_t STATE_HEARTBEAT_MS = 30000;
constexpr uint32_t LCD_INTERVAL_MS = 1000;
constexpr uint32_t MQTT_RETRY_MS = 5000;
constexpr uint32_t DOOR_MOVE_MS = 700;
constexpr uint32_t GATE_AUTO_CLOSE_MS = 5000;
constexpr uint32_t BUZZER_BEEP_MS = 400;

// Rule tuning
constexpr int PRESENCE_CONSECUTIVE = 3;
#ifdef TARGET_ROOM
constexpr float PRESENCE_CLEAR_MARGIN_CM = 3;
#else
constexpr float PRESENCE_CLEAR_MARGIN_CM = 10;
#endif
constexpr int LIGHT_HYSTERESIS_PCT = 5;
constexpr int DHT_FAILS_BEFORE_EVENT = 3;

// ESP8266 only: cooperative networking and serial window (the SRF05 takes over TX/RX after the log window)
constexpr uint32_t SERIAL_LOG_MAX_MS = 60000;          // hard cap after boot
constexpr uint32_t SERIAL_LOG_AFTER_MQTT_MS = 5000;    // closes this long after the first MQTT connect
constexpr uint32_t NET_CONNECT_TIMEOUT_MS = 3000;      // TCP connect / read timeout
constexpr uint32_t TLS_MIN_FREE_HEAP = 30000;          // BearSSL needs ~22 KB of buffers; skip the attempt below this
constexpr int GAS_NET_GUARD_PCT = 80;                  // no connect attempt when gas_raw >= this % of the threshold
