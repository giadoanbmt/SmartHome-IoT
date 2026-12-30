// Smart home (ESP32) / smart room (ESP8266, -DTARGET_ROOM) node. Message format: docs/mqtt-contract.md
// ESP32: safety rules (gas -> buzzer/fan/LCD) run in loop() and never wait for the network: all WiFi/MQTT(S)
// connecting, keep-alive and socket I/O live in a separate FreeRTOS task (netTask, core 0).
// ESP8266 (single core): networking is cooperative (net_esp8266.cpp); connect attempts are bounded and are not
// started while the gas rules are active or close to firing (see netConnectAllowed()).
#include <Arduino.h>
#include <ArduinoJson.h>
#include <sys/time.h>

#ifdef ESP32
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <atomic>

#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "isrg_root_ca.h"
#else
#include <ESP8266WiFi.h>

#include "net.h"
#endif

#include "config.h"
#include "device_config.h"
#include "hardware.h"
#include "log.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#warning "include/secrets.h not found: building with placeholder values from secrets.example.h"
#include "secrets.example.h"
#endif

namespace {

// MQTT_USE_TLS (secrets.h): 1 = MQTTS with certificate validation against ISRG Root X1 (Let's Encrypt), 0 = plain TCP (LAN).
#ifndef MQTT_USE_TLS
#define MQTT_USE_TLS 0
#endif
#ifdef ESP32
#if MQTT_USE_TLS
WiFiClientSecure wifiClient;
#else
WiFiClient wifiClient;
#endif
PubSubClient mqtt(wifiClient);  // owned by netTask: loop() must never call mqtt.* (PubSubClient is not thread-safe)
#endif
DeviceConfig cfg;
String topicBase;  // "home/<device_id>/"

struct Readings {
  float tempC = NAN, humidity = NAN;
  int gasRaw = 0, lightRaw = 0, lightPct = 0;
  float distanceCm = NAN;
} rd;

enum class Door { Closed, Open, Moving };

// Capabilities announced in `state` (docs/mqtt-contract.md). Absent on old firmware = full home set.
const char* const CAPABILITIES[] = {
#if HAS_DOOR
    "door",
#endif
#if HAS_PRESENCE
    "presence",
#endif
#if LIGHT_DIGITAL
    "light_digital",
#else
    "light_analog",
#endif
    "rgb", "relay", "buzzer", "lcd",
#ifdef TARGET_ROOM
    "rgb_3color",  // LED_3COLOR
#endif
};

struct State {
  Door door = Door::Closed;
  bool doorTargetOpen = false;
  uint32_t doorMoveStarted = 0;
  bool relay = false, relayBeforeAlarm = false;
  RGB rgb{255, 136, 0};
#ifdef TARGET_ROOM
  uint8_t rgbBrightness = 0;  // room: lamp off by default, only the night light when dark
#else
  uint8_t rgbBrightness = 80;
#endif
  bool yardLight = false;
  bool gasAlarm = false, buzzerSilenced = false, buzzerManual = false;
  bool presence = false;
  int nearCount = 0, farCount = 0;
  bool gateAutoOpened = false;
  uint32_t gateCloseAt = 0;  // 0 = no pending auto-close
  int dhtFails = 0;
  bool dhtErrorReported = false;
} st;

bool outputsDirty = true, statePending = true, bootReported = false;
uint32_t bootMs, lastAnalog, lastDht, lastDistance, lastTelemetry, lastStateSent, lastLcd;

// ---------- Network task <-> loop() hand-off ----------
// netTask writes mqttUp / mqttJustConnected; loop() reads them. Messages cross only through the two queues
// (copied by value), so no lock is ever held across a blocking network call.
#ifdef ESP32
struct OutMsg {  // loop() -> netTask
  char sub[12];  // topic suffix after "home/<id>/": state, telemetry, event, ack
  bool retained;
  uint16_t len;
  char payload[512];
};
struct InMsg {  // netTask -> loop()
  char topic[96];
  uint16_t len;
  uint8_t payload[768];
};
constexpr int OUT_QUEUE_LEN = 8, IN_QUEUE_LEN = 6;
QueueHandle_t outQueue, inQueue;
std::atomic<bool> mqttUpFlag{false};
std::atomic<bool> mqttJustConnected{false};  // set on every (re)connect: loop() re-publishes the state
bool netUp() { return mqttUpFlag; }
#else
bool netUp() { return net::up(); }
#endif

void changed() { outputsDirty = statePending = true; }
bool warmingUp() { return millis() - bootMs < GAS_WARMUP_MS; }
bool buzzerWanted() { return st.buzzerManual || (st.gasAlarm && !st.buzzerSilenced); }

// ---------- MQTT helpers ----------

int64_t epochMs() {
  struct timeval tv;
  gettimeofday(&tv, nullptr);
  if (tv.tv_sec < 1704067200) return 0;  // NTP not synced yet
  return (int64_t)tv.tv_sec * 1000 + tv.tv_usec / 1000;
}

void putTs(JsonDocument& d) {
  int64_t t = epochMs();
  if (t) d["ts"] = t;
  else d["ts"] = nullptr;
}

void putRounded(JsonDocument& d, const char* key, float v, float scale) {
  if (isnan(v)) d[key] = nullptr;
  else d[key] = roundf(v * scale) / scale;
}

// Never blocks: serializes into the outbound queue; netTask does the actual send. Returns false when offline,
// the queue is full or the message does not fit (callers keep their "pending" flag in that case).
bool publishJson(const char* sub, JsonDocument& doc, bool retained = false) {
  if (!netUp()) return false;
#ifdef ESP32
  static OutMsg m;  // only loop() publishes
  size_t n = serializeJson(doc, m.payload, sizeof m.payload);
  if (n == 0 || n >= sizeof m.payload || strlen(sub) >= sizeof m.sub) return false;
  strcpy(m.sub, sub);
  m.retained = retained;
  m.len = n;
  return xQueueSend(outQueue, &m, 0) == pdTRUE;
#else
  static char buf[512];
  size_t n = serializeJson(doc, buf, sizeof buf);
  if (n == 0 || n >= sizeof buf) return false;
  return net::publish(sub, buf, n, retained);
#endif
}

void publishEvent(const char* type, float value = NAN, const char* detail = nullptr) {
  JsonDocument d;
  putTs(d);
  d["type"] = type;
  if (!isnan(value)) d["value"] = roundf(value * 10) / 10;
  if (detail) d["detail"] = detail;
  publishJson("event", d);
}

#if HAS_DOOR
const char* doorName() {
  switch (st.door) {
    case Door::Open: return "open";
    case Door::Moving: return "moving";
    default: return "closed";
  }
}
#endif

bool publishState() {
  JsonDocument d;
  putTs(d);
#if HAS_DOOR
  d["door"] = doorName();
  d["door_angle"] = st.doorTargetOpen ? DOOR_OPEN_ANGLE : DOOR_CLOSED_ANGLE;
#endif
  d["variant"] = DEVICE_VARIANT;
  JsonArray caps = d["capabilities"].to<JsonArray>();
  for (const char* c : CAPABILITIES) caps.add(c);
  d["relay"] = st.relay;
  char hex[8];
  snprintf(hex, sizeof hex, "#%02X%02X%02X", st.rgb.r, st.rgb.g, st.rgb.b);
  d["rgb"] = hex;
  d["rgb_brightness"] = st.rgbBrightness;
  d["buzzer"] = buzzerWanted();
  d["gas_alarm"] = st.gasAlarm;
  d["presence"] = st.presence;
  d["yard_light"] = st.yardLight;
  d["auto_light"] = cfg.autoLight;
  d["config_version"] = cfg.version;
  return publishJson("state", d, true);
}

void publishTelemetry() {
  JsonDocument d;
  putTs(d);
  putRounded(d, "temp_c", rd.tempC, 10);
  putRounded(d, "humidity", rd.humidity, 1);
  d["gas_raw"] = rd.gasRaw;
  d["light_raw"] = rd.lightRaw;
  d["light_pct"] = rd.lightPct;
  putRounded(d, "distance_cm", rd.distanceCm, 10);
  d["gas_warmup"] = warmingUp();
  d["rssi"] = WiFi.RSSI();
  d["uptime_s"] = millis() / 1000;
  publishJson("telemetry", d);
}

// ---------- Actuators ----------

#if HAS_DOOR
void moveDoor(bool open) {
  if (st.door != Door::Moving && st.doorTargetOpen == open) return;  // already there
  hw::setServoAngle(open ? DOOR_OPEN_ANGLE : DOOR_CLOSED_ANGLE);
  st.doorTargetOpen = open;
  st.door = Door::Moving;
  st.doorMoveStarted = millis();
  changed();
}

void tickDoor() {
  if (st.door == Door::Moving && millis() - st.doorMoveStarted >= DOOR_MOVE_MS) {
    st.door = st.doorTargetOpen ? Door::Open : Door::Closed;
    changed();
  }
  if (st.gateCloseAt && (int32_t)(millis() - st.gateCloseAt) >= 0) {
    st.gateCloseAt = 0;
    st.gateAutoOpened = false;
    moveDoor(false);
  }
}
#endif

void applyOutputs() {
  hw::setRelay(st.relay);
  if (st.yardLight) hw::setRgb({YARD_LIGHT_R, YARD_LIGHT_G, YARD_LIGHT_B}, YARD_LIGHT_PCT);
  else hw::setRgb(st.rgb, st.rgbBrightness);
}

void tickBuzzer() {
  bool on = buzzerWanted() && (millis() / BUZZER_BEEP_MS) % 2 == 0;
  hw::setBuzzer(on);
}

// ---------- Edge rules ----------

void evalGas() {
  if (warmingUp()) return;
  if (!st.gasAlarm && rd.gasRaw >= cfg.gasThreshold) {
    st.gasAlarm = true;
    st.buzzerSilenced = false;
    st.relayBeforeAlarm = st.relay;
    if (cfg.autoFanOnGas) st.relay = true;
    publishEvent("gas_alarm", rd.gasRaw);
    changed();
  } else if (st.gasAlarm && rd.gasRaw < cfg.gasThreshold - cfg.gasHysteresis) {
    st.gasAlarm = false;
    st.buzzerSilenced = false;
    if (cfg.autoFanOnGas) st.relay = st.relayBeforeAlarm;
    publishEvent("gas_clear", rd.gasRaw);
    changed();
  }
}

void evalLight() {
  bool want = st.yardLight;
  if (!cfg.autoLight) want = false;
  else if (!st.yardLight && rd.lightPct < cfg.lightThresholdPct) want = true;
  else if (st.yardLight && rd.lightPct > cfg.lightThresholdPct + LIGHT_HYSTERESIS_PCT) want = false;
  if (want != st.yardLight) {
    st.yardLight = want;
    changed();
  }
}

void evalPresence() {
  bool hasEcho = !isnan(rd.distanceCm);
  bool near = hasEcho && rd.distanceCm < cfg.presenceDistanceCm;
  bool far = !hasEcho || rd.distanceCm > cfg.presenceDistanceCm + PRESENCE_CLEAR_MARGIN_CM;
  if (!st.presence) {
    st.nearCount = near ? st.nearCount + 1 : 0;
    if (st.nearCount < PRESENCE_CONSECUTIVE) return;
    st.presence = true;
    st.nearCount = 0;
    st.gateCloseAt = 0;
    publishEvent("presence_detected", rd.distanceCm);
#if HAS_DOOR
    if (cfg.autoOpenGate && !st.doorTargetOpen) {
      st.gateAutoOpened = true;
      moveDoor(true);
    }
#endif
    changed();
  } else {
    st.farCount = far ? st.farCount + 1 : 0;
    if (st.farCount < PRESENCE_CONSECUTIVE) return;
    st.presence = false;
    st.farCount = 0;
    publishEvent("presence_cleared", rd.distanceCm);
#if HAS_DOOR
    if (st.gateAutoOpened) st.gateCloseAt = millis() + GATE_AUTO_CLOSE_MS;
#endif
    changed();
  }
}

void readDht() {
  float t, h;
  if (hw::readDht(t, h)) {
    rd.tempC = t;
    rd.humidity = h;
    st.dhtFails = 0;
    st.dhtErrorReported = false;
    return;
  }
  if (++st.dhtFails >= DHT_FAILS_BEFORE_EVENT) {
    rd.tempC = rd.humidity = NAN;
    if (!st.dhtErrorReported && netUp()) {
      publishEvent("sensor_error", NAN, "dht11");
      st.dhtErrorReported = true;
    }
  }
}

// ---------- Commands & config ----------

bool parseHex(const char* s, RGB& out) {
  if (!s || strlen(s) != 7 || s[0] != '#') return false;
  for (int i = 1; i < 7; i++)
    if (!isxdigit((unsigned char)s[i])) return false;
  uint32_t v = strtoul(s + 1, nullptr, 16);
  out = {uint8_t(v >> 16), uint8_t(v >> 8), uint8_t(v)};
  return true;
}

// LED_3COLOR: nearest of red / yellow / green by hue (black stays off, greys and white become yellow).
RGB snap3(RGB c) {
  uint8_t mx = max(c.r, max(c.g, c.b)), mn = min(c.r, min(c.g, c.b));
  if (mx == 0) return {0, 0, 0};
  if (mx - mn < 40) return {255, 255, 0};
  float d = mx - mn, h;
  if (mx == c.r) h = 60.0f * fmodf((c.g - c.b) / d + 6.0f, 6.0f);
  else if (mx == c.g) h = 60.0f * ((c.b - c.r) / d + 2.0f);
  else h = 60.0f * ((c.r - c.g) / d + 4.0f);
  if (h >= 240.0f || h < 30.0f) return {255, 0, 0};  // magenta/pink/violet -> red
  if (h < 90.0f) return {255, 255, 0};
  return {0, 255, 0};                                  // green, cyan, blue -> green
}

void handleConfig(const JsonDocument& doc) {
  String err;
  DeviceConfig next = cfg;
  if (!configFromJson(doc.as<JsonVariantConst>(), next, err)) {
    publishEvent("config_rejected", NAN, err.c_str());
    return;
  }
  cfg = next;
  configSave(cfg);
  changed();
}

String handleCommand(const String& actuator, const JsonDocument& doc) {
#if HAS_DOOR
  if (actuator == "door") {
    const char* a = doc["action"] | "";
    if (!strcmp(a, "open")) moveDoor(true);
    else if (!strcmp(a, "close")) moveDoor(false);
    else return "invalid_action";
    st.gateAutoOpened = false;  // manual command takes over
    st.gateCloseAt = 0;
    return "";
  }
#endif
  if (actuator == "relay") {
    if (!doc["on"].is<bool>()) return "invalid_on";
    bool on = doc["on"];
    if (!on && st.gasAlarm && cfg.autoFanOnGas) return "gas_alarm_active";
    st.relay = on;
    changed();
    return "";
  }
  if (actuator == "rgb") {
    RGB c;
    if (!parseHex(doc["color"] | "", c)) return "invalid_color";
    st.rgb = LED_3COLOR ? snap3(c) : c;
    if (doc["brightness"].is<int>()) st.rgbBrightness = constrain(doc["brightness"].as<int>(), 0, 100);
    changed();
    return "";
  }
  if (actuator == "buzzer") {
    if (!doc["on"].is<bool>()) return "invalid_on";
    if (doc["on"].as<bool>()) {
      st.buzzerManual = true;
    } else {
      st.buzzerManual = false;
      if (st.gasAlarm) st.buzzerSilenced = true;
    }
    changed();
    return "";
  }
  return "unknown_command";
}

void processInbound(const char* topic, const uint8_t* payload, unsigned int len) {  // runs in loop()
  String t(topic);
  if (!t.startsWith(topicBase)) return;
  String sub = t.substring(topicBase.length());
  JsonDocument doc;
  DeserializationError jsonErr = deserializeJson(doc, payload, len);

  if (sub == "config") {
    if (len == 0) return;  // retained message cleared
    if (jsonErr) publishEvent("config_rejected", NAN, "invalid_json");
    else handleConfig(doc);
    return;
  }
  if (!sub.startsWith("cmd/")) return;

  String err = jsonErr ? String("invalid_json") : handleCommand(sub.substring(4), doc);
  JsonDocument ack;
  const char* id = jsonErr ? nullptr : doc["id"].as<const char*>();
  if (id) ack["id"] = id;
  else ack["id"] = nullptr;
  ack["ok"] = err.isEmpty();
  if (err.isEmpty()) ack["error"] = nullptr;
  else ack["error"] = err;
  publishJson("ack", ack);
}

#ifdef ESP32
// ---------- Network task (core 0) ----------
// Owns WiFiClient(Secure) + PubSubClient. Every call that can block (DNS, TCP connect, TLS handshake, socket
// reads/writes) happens here, so loop() keeps running the safety rules while the server or WiFi is down.

void onMqttMessage(char* topic, byte* payload, unsigned int len) {  // called inside mqtt.loop() on netTask
  static InMsg m;
  if (len > sizeof m.payload || strlen(topic) >= sizeof m.topic) {
    LOGLN("MQTT: message too large, dropped");
    return;
  }
  strcpy(m.topic, topic);
  memcpy(m.payload, payload, len);
  m.len = len;
  if (xQueueSend(inQueue, &m, 0) != pdTRUE) LOGLN("MQTT: inbound queue full, dropped");
}

bool mqttConnect() {
  String statusTopic = topicBase + "status";
  if (!mqtt.connect(DEVICE_ID, DEVICE_ID, MQTT_PASSWORD, statusTopic.c_str(), 1, true, "offline")) {
    LOGF("MQTT connect failed, rc=%d\n", mqtt.state());
    return false;
  }
  mqtt.publish(statusTopic.c_str(), "online", true);
  mqtt.subscribe((topicBase + "cmd/#").c_str(), 1);
  mqtt.subscribe((topicBase + "config").c_str(), 1);
  return true;
}

void netTask(void*) {
  static const uint32_t BACKOFF_MS[] = {MQTT_RETRY_MS, 10000, 30000, 60000};  // 5, 10, 30, 60 s, then stays 60 s
  static OutMsg out;
  size_t attempt = 0;
  uint32_t nextTry = 0;
  for (;;) {
    bool wifiOk = WiFi.status() == WL_CONNECTED;
    static bool wasWifiOk = false;
    if (wifiOk && !wasWifiOk) {  // WiFi (re)appeared: try MQTT at once instead of waiting out an old back-off
      attempt = 0;
      nextTry = 0;
    }
    wasWifiOk = wifiOk;
    if (!wifiOk || !mqtt.connected()) {
      if (mqttUpFlag.exchange(false)) LOGLN("MQTT down");
      if (!wifiOk && mqtt.connected()) mqtt.disconnect();  // drop the stale socket so a reconnect starts clean
      bool timeOk = true;
#if MQTT_USE_TLS
      // Certificate validation needs the wall clock (NTP); without it every handshake would fail on "not yet valid".
      timeOk = time(nullptr) >= 1700000000;
#endif
      if (wifiOk && timeOk && (int32_t)(millis() - nextTry) >= 0) {
        if (mqttConnect()) {
          LOGLN("MQTT connected");
          attempt = 0;
          nextTry = millis() + MQTT_RETRY_MS;  // if the broker drops us right away, do not reconnect in a tight loop
          mqttUpFlag = true;
          mqttJustConnected = true;
        } else {
          nextTry = millis() + BACKOFF_MS[attempt];
          if (attempt + 1 < sizeof BACKOFF_MS / sizeof BACKOFF_MS[0]) attempt++;
        }
      }
      // drop whatever loop() queued meanwhile; state is re-sent after reconnecting
      while (xQueueReceive(outQueue, &out, 0) == pdTRUE) {}
      vTaskDelay(pdMS_TO_TICKS(200));
      continue;
    }
    mqtt.loop();
    while (xQueueReceive(outQueue, &out, 0) == pdTRUE) {
      String topic = topicBase + out.sub;
      mqtt.publish(topic.c_str(), reinterpret_cast<const uint8_t*>(out.payload), out.len, out.retained);
    }
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

#else
// ---------- Network gating (ESP8266: connects block loop()) ----------
// A connect attempt can block for several seconds, so never start one while the gas rules are firing or close to it.
// Warm-up is excluded exactly like the alarm itself: no alarm can fire then.
bool netConnectAllowed() {
  if (warmingUp()) return true;
  if (st.gasAlarm) {
    // Buzzer, fan and LCD are already on. Still try to reach the server once a minute so the alert gets out.
    static uint32_t lastOpen = 0;
    if (millis() - lastOpen < 60000) return false;
    lastOpen = millis();
    return true;
  }
  return rd.gasRaw < (int32_t)cfg.gasThreshold * GAS_NET_GUARD_PCT / 100;
}
#endif

// ---------- LCD ----------

void updateLcd() {
  char l1[17], l2[17];
  if (st.gasAlarm) {
    snprintf(l1, sizeof l1, "!! GAS LEAK !!");
    snprintf(l2, sizeof l2, "Gas:%d %s", rd.gasRaw, st.buzzerSilenced ? "muted" : "ALARM");
  } else {
    if (isnan(rd.tempC)) snprintf(l1, sizeof l1, "T:--.-C H:--%%");
    else snprintf(l1, sizeof l1, "T:%.1fC H:%d%%", rd.tempC, (int)lroundf(rd.humidity));
    if ((millis() / 4000) % 2 == 0) {
      if (warmingUp())
        snprintf(l2, sizeof l2, "Gas warmup %lus", (unsigned long)((GAS_WARMUP_MS - (millis() - bootMs)) / 1000));
      else
#if HAS_DOOR
        snprintf(l2, sizeof l2, "Gas:%d Door:%s", rd.gasRaw, st.door == Door::Open ? "O" : st.door == Door::Closed ? "C" : "~");
#else
        snprintf(l2, sizeof l2, "Gas:%d", rd.gasRaw);
#endif
    } else {
      snprintf(l2, sizeof l2, "Lt:%d%% Net:%s", rd.lightPct, netUp() ? "OK" : WiFi.isConnected() ? "MQTT?" : "WiFi?");
    }
  }
  hw::lcdPrint(l1, l2);
}

}  // namespace

void setup() {
  Serial.begin(115200);
  bootMs = millis();
  hw::begin();
  configLoad(cfg);
  if (LED_3COLOR) st.rgb = snap3(st.rgb);
  hw::setServoAngle(DOOR_CLOSED_ANGLE);
  applyOutputs();
  hw::lcdPrint(HAS_DOOR ? "Smart Home" : "Smart Room", "Booting...");

  topicBase = String("home/") + DEVICE_ID + "/";
#ifdef ESP32
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  configTime(0, 0, "pool.ntp.org", "time.google.com");

  wifiClient.setTimeout(3);  // seconds: TCP connect timeout (and read timeout); only ever blocks netTask
#if MQTT_USE_TLS
  wifiClient.setCACert(ISRG_ROOT_X1);
  wifiClient.setHandshakeTimeout(3);  // seconds
#endif
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
  mqtt.setBufferSize(1024);
  mqtt.setKeepAlive(15);
  mqtt.setSocketTimeout(3);

  outQueue = xQueueCreate(OUT_QUEUE_LEN, sizeof(OutMsg));
  inQueue = xQueueCreate(IN_QUEUE_LEN, sizeof(InMsg));
  // Core 0 shares with the WiFi stack; loop() (core 1) runs the sensors and safety rules undisturbed.
  if (xTaskCreatePinnedToCore(netTask, "net", 16384, nullptr, 1, nullptr, 0) != pdPASS)
    LOGLN("netTask start failed: running offline");
#else
  net::begin(topicBase.c_str(), processInbound);
#endif
}

void loop() {
  uint32_t now = millis();

#ifdef ESP32
  static InMsg in;
  while (xQueueReceive(inQueue, &in, 0) == pdTRUE) processInbound(in.topic, in.payload, in.len);
  if (mqttJustConnected.exchange(false)) statePending = true;
#else
  // Cooperative network step (may block up to the bounded connect timeouts, never while gas is near its threshold).
  hw::tick();
  net::poll(netConnectAllowed());
  if (net::takeJustConnected()) {
    statePending = true;
    hw::noteMqttConnected();
    if (st.gasAlarm) publishEvent("gas_alarm", rd.gasRaw);  // the original event was lost while offline
  }
#endif

  if (now - lastAnalog >= ANALOG_INTERVAL_MS) {
    lastAnalog = now;
    rd.gasRaw = hw::readGasRaw();
    rd.lightRaw = hw::readLightRaw();
    rd.lightPct = hw::lightPct(rd.lightRaw);
    evalGas();
    evalLight();
  }
  if (now - lastDht >= DHT_INTERVAL_MS) {
    lastDht = now;
    readDht();
  }
  if (HAS_PRESENCE && hw::presenceReady() && now - lastDistance >= DISTANCE_INTERVAL_MS) {
    lastDistance = now;
    rd.distanceCm = hw::readDistanceCm();
    evalPresence();
  }

#if HAS_DOOR
  tickDoor();
#endif
  tickBuzzer();
  if (outputsDirty) {
    applyOutputs();
    outputsDirty = false;
  }

  if (netUp()) {
    if (!bootReported) {
      publishEvent("boot");
      bootReported = true;
    }
    if ((statePending || now - lastStateSent >= STATE_HEARTBEAT_MS) && publishState()) {
      statePending = false;
      lastStateSent = now;
    }
    if (now - lastTelemetry >= cfg.telemetryIntervalMs) {
      lastTelemetry = now;
      publishTelemetry();
    }
  }

  if (now - lastLcd >= LCD_INTERVAL_MS) {
    lastLcd = now;
    updateLcd();
  }
}
