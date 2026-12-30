#pragma once
// ESP8266 smart-room node (NodeMCU v2 / Wemos D1 mini labels). See README.md "Smart room (ESP8266)".
namespace pins {
constexpr uint8_t LCD_SCL = 5;      // D1
constexpr uint8_t LCD_SDA = 4;      // D2
constexpr uint8_t DHT = 0;          // D3 (boot strap: must be HIGH at boot; the DHT11 pull-up does that)
constexpr uint8_t RELAY = 2;        // D4 (boot strap: HIGH at boot; with an active-high module the relay clicks on briefly at boot; on-board LED)
constexpr uint8_t LIGHT_DO = 16;    // D0 (no interrupts/PWM; a plain digital input is fine)
// Lamp: an RGB LED, or with LED_3COLOR a 3-LED module (R / Y / G): D5 = red, D6 = yellow, D8 = green.
constexpr uint8_t RGB_R = 14;       // D5
constexpr uint8_t RGB_G = 12;       // D6
constexpr uint8_t RGB_B = 15;       // D8 (boot strap: must be LOW at boot; an LED to GND keeps it low)
constexpr uint8_t BUZZER = 13;      // D7. Not on D8: a low-level-trigger module pulls its input up and blocks boot
// SRF05 shares the UART with the serial log (see SERIAL_DEBUG). ECHO is on TX because the NodeMCU's
// USB-UART drives RX through 470 ohm: a divided ECHO on RX could never pull it low while USB is plugged in.
constexpr uint8_t US_TRIG = 3;      // RX
constexpr uint8_t US_ECHO = 1;      // TX: ECHO through a 5V -> 3.3V divider
}  // namespace pins
