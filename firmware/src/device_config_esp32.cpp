// Config persistence on ESP32: NVS via Preferences.
#include <Preferences.h>

#include "device_config.h"

namespace {
constexpr const char* NVS_NS = "smarthome";
constexpr const char* NVS_KEY = "cfg";
}  // namespace

void configLoad(DeviceConfig& c) {
  Preferences p;
  if (!p.begin(NVS_NS, true)) return;  // namespace not created yet: keep defaults
  String s = p.getString(NVS_KEY, "");
  p.end();
  if (s.isEmpty()) return;
  JsonDocument d;
  if (deserializeJson(d, s)) return;
  String err;
  configFromJson(d.as<JsonVariantConst>(), c, err);
}

void configSave(const DeviceConfig& c) {
  JsonDocument d;
  configToJson(c, d.to<JsonObject>());
  String s;
  serializeJson(d, s);
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  p.putString(NVS_KEY, s);
  p.end();
}
