# Build plan

## Confirmed decisions (2026-12-19)
- Stack: ESP32 firmware (Arduino framework, PlatformIO) · Mosquitto · FastAPI (async) · PostgreSQL · Vue 3 + TS.
- One ESP32 (`esp32-01`); `device_id` kept everywhere so more nodes can be added.
- HY-SRF05 = gate presence detection. Relay = ventilation fan. RGB LED doubles as yard light.
- Runs locally with Docker Compose now; must stay cloud-deployable later (all config via env, no hard-coded hosts; TLS for MQTT/HTTPS added at deploy time).
- Telegram notifications for alerts (bot token + chat id via env).
- Safety logic (gas → buzzer/fan/LCD) runs on the ESP32 and must not depend on the server.

## Confirmed decisions (2026-12-20, phase 6)
- Deploy: one Linux VPS with its own domain, whole stack via Docker Compose (`infra/docker-compose.prod.yml`); the ESP32 connects over the Internet. The dev workflow (`infra/docker-compose.yml`, uvicorn --reload, npm run dev, simulator) is unchanged.
- Reverse proxy + HTTPS: Caddy (automatic Let's Encrypt) serves the built frontend and proxies `/api` (REST + WebSocket) to the backend.
- MQTT over the Internet: MQTTS on 8883 using the same Let's Encrypt certificate (Mosquitto copies it from Caddy's storage and reloads on renewal); 1883 is not published in production. Firmware: `MQTT_USE_TLS` + `MQTT_PORT` in `secrets.h` (LAN plain 1883 still works); simulator `--tls`.
- Data retention: raw readings 30 days; hourly aggregates (`readings_hourly`) 1 year, used by history `bucket=1h|1d` for ranges older than raw retention; commands, events and resolved alerts 90 days. Periodic backend task, configurable via env.

## Confirmed decisions (2026-12-20, ESP8266 smart-room variant)
- A second firmware target `esp8266room` (NodeMCU v2 / Wemos D1 mini) next to `esp32dev`: bedroom node `room-01`, no servo/door/gate. One codebase; platform pieces in `*_esp32.cpp` / `*_esp8266.cpp`, rules shared.
- HY-SRF05 on TX/RX (GPIO1/3): the serial log runs only after boot (until 5 s after the first MQTT connect, hard cap 60 s), then `Serial.end()` and the pins go to the sensor. Env `esp8266room_debug` keeps the log and disables the SRF05.
- Light: 4-pin LM393 module, DO only (AO impossible: the single ADC is the MQ-2) -> `light_pct` 0/100. Auto light = warm dim night light.
- Single core: cooperative, bounded MQTT connects with back-off, never started while gas is >= 80 % of the threshold or alarming. Plain MQTT recommended in the LAN; TLS (BearSSL) optional.
- Devices announce `variant` + `capabilities` in the retained `state`; backend stores them and rejects commands for missing actuators; UI hides what does not exist.

## Phases
| # | Scope | Done when |
|---|---|---|
| 0 | Repo layout, `infra/docker-compose.yml` (Mosquitto with auth+ACL, Postgres), `docs/mqtt-contract.md` | ✅ broker auth/ACL smoke-tested |
| 1 | `firmware/`: WiFi/MQTT reconnect, sensors, actuators, edge rules, LCD, NVS config, NTP. Plus `tools/simulator` (Python fake ESP32) | Telemetry visible with `mosquitto_sub`; commands move servo/relay; simulator speaks the same contract. ✅ firmware builds (`pio run`); simulator verified end-to-end against the broker. Hardware test pending |
| 2 | `backend/`: MQTT ingest → DB (Alembic), device/state API, command API with ack tracking, WebSocket fan-out, JWT auth | API returns latest readings; API command reaches device and state round-trips. ✅ 29 tests pass (auth, ingest, commands, readings, WebSocket). ✅ End-to-end verified with broker + simulator (commands, ack, state, readings, events, WebSocket) |
| 3 | `frontend/`: login, realtime dashboard, control page | Control the device from the browser. ✅ type-check + build pass, dev proxy verified (REST + WS). Unit tests written, not run yet (installing the test runner is blocked by a hook); browser check by the user pending |
| 4 | Alert rule engine (thresholds, hysteresis, cooldown, offline detection), alerts page/banner, Telegram notifier | Gas test triggers web alert + Telegram within ~2 s. ✅ backend 39 tests pass, frontend builds. Pending: migration (user), real Telegram test (needs bot token), browser check |
| 5 | History charts (bucketed queries), settings page that publishes retained `config` | Threshold change on web is applied by the ESP32. ✅ code + 44 backend tests, frontend builds; also alert-rule editor. Migration applied, config round-trip verified with the simulator (v1 applied in 0.28 s), UI redesigned and screenshot-checked. |
| 6 | Hardening: roles, tests, backend/frontend containers in compose, deploy notes (TLS, reverse proxy), data retention | Code + docs written, 64 backend tests pass, firmware builds (plain and TLS). Pending (user): migration, infra/.env, DNS + first deploy on the VPS, flash TLS firmware, verify images build |

Phases 2–5 can be developed against `tools/simulator` without hardware.
