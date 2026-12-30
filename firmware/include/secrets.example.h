#pragma once
// Copy to include/secrets.h (git-ignored) and fill in real values.
#define WIFI_SSID "your-wifi-ssid"
#define WIFI_PASSWORD "your-wifi-password"
// LAN dev (docker-compose.yml):   MQTT_HOST = LAN IP of the PC, MQTT_PORT 1883, MQTT_USE_TLS 0
// Production (docker-compose.prod.yml): MQTT_HOST = your domain (must match the certificate), MQTT_PORT 8883, MQTT_USE_TLS 1
#define MQTT_HOST "192.168.1.10"
#define MQTT_PORT 1883
#define MQTT_USE_TLS 0
// DEVICE_ID is also the MQTT username (ACL relies on this) and must equal MQTT_DEVICE_USER in infra/.env.
#ifdef TARGET_ROOM
#define DEVICE_ID "room-01"       // ESP8266 smart-room node
#else
#define DEVICE_ID "esp32-01"
#endif
#define MQTT_PASSWORD "change-me-device"
