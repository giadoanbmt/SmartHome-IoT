#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>

// Runtime config pushed by the server on the retained `config` topic and persisted in NVS.
struct DeviceConfig {
  uint32_t version = 0;
  int gasThreshold = 1500;
  int gasHysteresis = 200;
  bool autoLight = true;
  int lightThresholdPct = 25;
  bool autoFanOnGas = true;
  float presenceDistanceCm = 30;
  bool autoOpenGate = false;
  uint32_t telemetryIntervalMs = 2000;
};

// Merges `src` into `out` (missing fields keep their value). On error `out` is untouched.
bool configFromJson(JsonVariantConst src, DeviceConfig& out, String& err);
void configToJson(const DeviceConfig& c, JsonObject dst);
void configLoad(DeviceConfig& c);
void configSave(const DeviceConfig& c);
