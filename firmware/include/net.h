#pragma once
// ESP8266 cooperative MQTT client (single core: connects run inside loop() and are bounded by timeouts).
#include <Arduino.h>
namespace net {
using MessageFn = void (*)(const char* topic, const uint8_t* payload, unsigned len);
void begin(const char* topicBase, MessageFn onMessage);
// One step: keep-alive/inbound dispatch when connected, otherwise (if allowConnect) a bounded reconnect attempt.
void poll(bool allowConnect);
bool up();
bool takeJustConnected();
bool publish(const char* sub, const char* payload, size_t len, bool retained);
}  // namespace net
