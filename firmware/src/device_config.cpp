#include "device_config.h"

namespace {
template <typename T>
bool readNum(JsonVariantConst src, const char* key, T& out, T lo, T hi, String& err) {
  JsonVariantConst v = src[key];
  if (v.isNull()) return true;
  if (!v.is<T>()) { err = String("bad_type:") + key; return false; }
  T x = v.as<T>();
  if (x < lo || x > hi) { err = String("out_of_range:") + key; return false; }
  out = x;
  return true;
}

bool readBool(JsonVariantConst src, const char* key, bool& out, String& err) {
  JsonVariantConst v = src[key];
  if (v.isNull()) return true;
  if (!v.is<bool>()) { err = String("bad_type:") + key; return false; }
  out = v.as<bool>();
  return true;
}
}  // namespace

bool configFromJson(JsonVariantConst src, DeviceConfig& out, String& err) {
  if (!src.is<JsonObjectConst>()) { err = "not_an_object"; return false; }
  DeviceConfig n = out;
  bool ok = readNum<uint32_t>(src, "version", n.version, 0, UINT32_MAX, err) &&
            readNum<int>(src, "gas_threshold", n.gasThreshold, 100, 4095, err) &&
            readNum<int>(src, "gas_hysteresis", n.gasHysteresis, 0, 4095, err) &&
            readBool(src, "auto_light", n.autoLight, err) &&
            readNum<int>(src, "light_threshold_pct", n.lightThresholdPct, 0, 100, err) &&
            readBool(src, "auto_fan_on_gas", n.autoFanOnGas, err) &&
            readNum<float>(src, "presence_distance_cm", n.presenceDistanceCm, 2, 400, err) &&
            readBool(src, "auto_open_gate", n.autoOpenGate, err) &&
            readNum<uint32_t>(src, "telemetry_interval_ms", n.telemetryIntervalMs, 500, 60000, err);
  if (!ok) return false;
  if (n.gasHysteresis >= n.gasThreshold) { err = "gas_hysteresis_ge_threshold"; return false; }
  out = n;
  return true;
}

void configToJson(const DeviceConfig& c, JsonObject d) {
  d["version"] = c.version;
  d["gas_threshold"] = c.gasThreshold;
  d["gas_hysteresis"] = c.gasHysteresis;
  d["auto_light"] = c.autoLight;
  d["light_threshold_pct"] = c.lightThresholdPct;
  d["auto_fan_on_gas"] = c.autoFanOnGas;
  d["presence_distance_cm"] = c.presenceDistanceCm;
  d["auto_open_gate"] = c.autoOpenGate;
  d["telemetry_interval_ms"] = c.telemetryIntervalMs;
}
