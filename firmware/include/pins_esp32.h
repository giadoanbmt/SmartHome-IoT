#pragma once
// ESP32 smart-home node pin map (see README.md)
namespace pins {
constexpr uint8_t LCD_SDA = 21, LCD_SCL = 22;
constexpr uint8_t DHT = 4;
constexpr uint8_t MQ2 = 35;  // ADC1, input only
constexpr uint8_t LDR = 34;  // ADC1, input only
constexpr uint8_t US_TRIG = 5, US_ECHO = 18;
constexpr uint8_t SERVO = 13;
constexpr uint8_t RELAY = 26;
constexpr uint8_t RGB_R = 25, RGB_G = 33, RGB_B = 32;
constexpr uint8_t BUZZER = 27;
}  // namespace pins
