// Config persistence on ESP8266: JSON file on LittleFS (NVS equivalent). Written via a temp file + rename so a
// power cut mid-write leaves the previous config intact.
#include <LittleFS.h>

#include "device_config.h"

namespace {
constexpr const char* CFG_PATH = "/cfg.json";
constexpr const char* CFG_TMP = "/cfg.tmp";
bool fsReady = false;

bool mountFs() {
  if (!fsReady) fsReady = LittleFS.begin();  // formats the partition on first use
  return fsReady;
}
}  // namespace

void configLoad(DeviceConfig& c) {
  if (!mountFs()) return;
  File f = LittleFS.open(CFG_PATH, "r");
  if (!f) return;
  JsonDocument d;
  DeserializationError e = deserializeJson(d, f);
  f.close();
  if (e) return;
  String err;
  configFromJson(d.as<JsonVariantConst>(), c, err);
}

void configSave(const DeviceConfig& c) {
  if (!mountFs()) return;
  JsonDocument d;
  configToJson(c, d.to<JsonObject>());
  File f = LittleFS.open(CFG_TMP, "w");
  if (!f) return;
  size_t n = serializeJson(d, f);
  f.close();
  if (n == 0) {
    LittleFS.remove(CFG_TMP);
    return;
  }
  LittleFS.rename(CFG_TMP, CFG_PATH);
}
