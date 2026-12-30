// ESP8266 cooperative MQTT(S) client. One core: every connect attempt blocks loop(), so attempts are bounded
// (TCP/handshake timeouts), backed off 5/10/30/60 s and only started when main.cpp says the gas rules are quiet.
#include "net.h"

#include <ESP8266WiFi.h>
#include <PubSubClient.h>
#include <time.h>

#include "config.h"
#include "isrg_root_ca.h"
#include "log.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

#ifndef MQTT_USE_TLS
#define MQTT_USE_TLS 0
#endif

namespace {
#if MQTT_USE_TLS
BearSSL::WiFiClientSecure wifiClient;
BearSSL::X509List trustAnchors(ISRG_ROOT_X1);
#else
WiFiClient wifiClient;
#endif
PubSubClient mqtt(wifiClient);

net::MessageFn onMessage = nullptr;
String base;
bool isUp = false, justConnected = false, wasWifiOk = false;
size_t attempt = 0;
uint32_t nextTry = 0;

// Inbound messages are copied out of PubSubClient's buffer and dispatched after mqtt.loop() returns, because the
// handlers publish acks (PubSubClient reuses its buffer for publishing).
struct InMsg {
  char topic[96];
  uint16_t len;
  uint8_t payload[512];
};
constexpr int IN_SLOTS = 3;
InMsg inbox[IN_SLOTS];
int inCount = 0;

void onRaw(char* topic, byte* payload, unsigned int len) {
  if (len > sizeof inbox[0].payload || strlen(topic) >= sizeof inbox[0].topic || inCount >= IN_SLOTS) {
    LOGLN("MQTT: inbound message dropped");
    return;
  }
  InMsg& m = inbox[inCount++];
  strcpy(m.topic, topic);
  memcpy(m.payload, payload, len);
  m.len = len;
}

bool connectOnce() {
  String status = base + "status";
  if (!mqtt.connect(DEVICE_ID, DEVICE_ID, MQTT_PASSWORD, status.c_str(), 1, true, "offline")) {
    LOGF("MQTT connect failed, rc=%d\n", mqtt.state());
    return false;
  }
  mqtt.publish(status.c_str(), "online", true);
  mqtt.subscribe((base + "cmd/#").c_str(), 1);
  mqtt.subscribe((base + "config").c_str(), 1);
  return true;
}
}  // namespace

void net::begin(const char* topicBase, MessageFn cb) {
  base = topicBase;
  onMessage = cb;
  WiFi.persistent(false);  // do not wear the flash with credentials on every boot
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);  // returns at once; the SDK connects in the background
  configTime(0, 0, "pool.ntp.org", "time.google.com");

  wifiClient.setTimeout(NET_CONNECT_TIMEOUT_MS);  // ms on the ESP8266 core: TCP connect + read timeout
#if MQTT_USE_TLS
  wifiClient.setTrustAnchors(&trustAnchors);
#endif
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onRaw);
  mqtt.setBufferSize(1024);
  mqtt.setKeepAlive(15);
  mqtt.setSocketTimeout(NET_CONNECT_TIMEOUT_MS / 1000);
}

void net::poll(bool allowConnect) {
  static const uint32_t BACKOFF_MS[] = {5000, 10000, 30000, 60000};  // then stays at 60 s
  bool wifiOk = WiFi.status() == WL_CONNECTED;
  if (wifiOk && !wasWifiOk) {  // WiFi (re)appeared: try MQTT at once
    attempt = 0;
    nextTry = millis();
  }
  wasWifiOk = wifiOk;

  if (wifiOk && mqtt.connected()) {
    mqtt.loop();
    for (int i = 0; i < inCount; i++) onMessage(inbox[i].topic, inbox[i].payload, inbox[i].len);
    inCount = 0;
    return;
  }

  if (isUp) {
    isUp = false;
    LOGLN("MQTT down");
  }
  if (!wifiOk && mqtt.connected()) mqtt.disconnect();
  inCount = 0;
  if (!wifiOk || !allowConnect || (int32_t)(millis() - nextTry) < 0) return;

#if MQTT_USE_TLS
  // Certificate validation needs the wall clock, and BearSSL needs ~22 KB of heap for its buffers.
  if (time(nullptr) < 1700000000 || ESP.getFreeHeap() < TLS_MIN_FREE_HEAP) {
    static uint32_t lastLog = 0;
    if (millis() - lastLog > 30000) {
      lastLog = millis();
      LOGF("TLS connect skipped: time=%d heap=%u\n", time(nullptr) >= 1700000000, ESP.getFreeHeap());
    }
    return;
  }
  wifiClient.stop();  // release the previous session's buffers first
#endif
  if (connectOnce()) {
    LOGLN("MQTT connected");
    attempt = 0;
    nextTry = millis() + 5000;  // if the broker drops us at once, do not reconnect in a tight loop
    isUp = justConnected = true;
  } else {
    nextTry = millis() + BACKOFF_MS[attempt];
    if (attempt + 1 < sizeof BACKOFF_MS / sizeof BACKOFF_MS[0]) attempt++;
  }
}

bool net::up() { return isUp && mqtt.connected(); }

bool net::takeJustConnected() {
  bool j = justConnected;
  justConnected = false;
  return j;
}

bool net::publish(const char* sub, const char* payload, size_t len, bool retained) {
  if (!net::up()) return false;
  String topic = base + sub;
  return mqtt.publish(topic.c_str(), reinterpret_cast<const uint8_t*>(payload), len, retained);
}
