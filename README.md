# IoT Smart Home

Monitor and control an ESP32-based smart home model from the web, with alerts (web + Telegram).

| Folder | Content |
|---|---|
| `firmware/` | ESP32 firmware (PlatformIO, Arduino framework) |
| `backend/` | FastAPI: MQTT ingest, REST + WebSocket API, alert engine |
| `frontend/` | Vue 3 + TypeScript dashboard |
| `infra/` | Docker Compose: dev (Mosquitto + PostgreSQL) and production (Caddy, backend, Mosquitto MQTTS, PostgreSQL) |
| `tools/` | Dev tools (ESP32 simulator) |
| `docs/` | `mqtt-contract.md` (message spec), `plan.md` (phases & decisions) |

## Hardware (ESP32 pin map)
| Part | ESP32 pin | Role |
|---|---|---|
| LCD 1602 I2C | SDA 21 / SCL 22 | Local display of temp, humidity, alerts |
| DHT11 | 4 | Temperature & humidity |
| MQ-2 | 35 (ADC1, input only) | Gas / smoke |
| LDR | 34 (ADC1, input only) | Light level → auto yard light |
| HY-SRF05 | TRIG 5 / ECHO 18 | Gate presence (ECHO needs a 5V→3.3V divider) |
| Servo SG90 | 13 | Main door |
| Relay | 26 | Ventilation fan |
| RGB LED | R 25 / G 33 / B 32 | Decorative light, also yard light |
| Buzzer | 27 | Gas alarm |

Power the servo and relay from a separate 5V supply with common GND.

### Wiring notes (ESP32 GPIOs are 3.3V, not 5V tolerant)
- **MQ-2**: powered at 5V, its AO output reaches ~5V. Put a voltage divider before GPIO35 (e.g. 10 kΩ / 20 kΩ), same as the HY-SRF05 ECHO line. After changing the divider, recalibrate `gas_threshold`.
- **Relay**: some 5V active-low modules do not fully release with a 3.3V HIGH. If the relay stays on, use a module with a JD-VCC jumper (opto powered from 5V, IN from the ESP32), a 3.3V relay module, or an NPN transistor driver. Set `RELAY_ACTIVE_LOW` in `firmware/include/config.h` to match.
- **LCD 1602 I2C**: the backpack pulls SDA/SCL up to 5V. It usually works, but a logic-level shifter (or removing the backpack pull-ups and relying on 3.3V ones) is safer. If nothing shows, try `LCD_ADDR = 0x3F` and adjust the contrast potentiometer.
- **Buzzer**: a bare buzzer draws more current than a GPIO should supply; use a buzzer module (with transistor) or add an NPN transistor. Set `BUZZER_PASSIVE` to match (active = beeps on DC, passive = needs a tone).
- **RGB LED**: one current-limiting resistor per colour (~220–330 Ω). Set `RGB_COMMON_ANODE` to match the LED.
- **DHT11**: 3.3V supply is fine; bare sensors need a 10 kΩ pull-up on DATA (modules have one).
- **LDR**: wire the divider to 3.3V, not 5V. `LDR_BRIGHT_IS_HIGH = true` means the LDR is on the 3.3V side.
- **Gas calibration**: the MQ-2 needs a 120 s warm-up after boot (longer for a new sensor, ideally 24 h burn-in). Watch `gas_raw` on the dashboard in clean air, then set `gas_threshold` on the settings page.
- **First power-up**: connect LCD + DHT11 first and check telemetry with `mosquitto_sub`, then add relay, servo and MQ-2 one at a time. Full step-by-step checklist: `docs/hardware-test.md`.

### Before flashing
1. Copy `firmware/include/secrets.example.h` to `firmware/include/secrets.h` (git-ignored) and fill in WiFi SSID/password, `MQTT_HOST` (LAN IP of the machine running docker compose) and `MQTT_PASSWORD` (= `MQTT_DEVICE_PASSWORD` in `infra/.env`).
2. Set `MQTT_BIND=0.0.0.0` in `infra/.env` and allow port 1883 through the host firewall.
3. `cd firmware && pio run -t upload && pio device monitor`.

## Smart room (ESP8266 bedroom node)
Env `esp8266room` (NodeMCU v2 / Wemos D1 mini, CP2102 USB-UART). Same MQTT contract and edge rules, no servo/door/gate, device id `room-01`.
Step-by-step wiring (Vietnamese): `docs/wiring-esp8266-room.md`.

| Part | Pin | Notes |
|---|---|---|
| LCD 1602 I2C | D1 (GPIO5) SCL / D2 (GPIO4) SDA | LCD VCC on 5V (VIN) |
| MQ-2 AO | A0 via 10k/20k divider | 10-bit ADC scaled to 0-4095, so thresholds match the ESP32 scale (recalibrate `gas_threshold`) |
| DHT11 | D3 (GPIO0) | boot pin: HIGH at boot, the module pull-up does it |
| Relay (fan), active-high module | D4 (GPIO2) | `RELAY_ACTIVE_LOW = false` for room (the fitted module); boot pin: HIGH at boot, so the relay clicks on briefly at boot; on-board LED shares it |
| Light module DO (4-pin LM393) | D0 (GPIO16) | digital only: `light_pct` is 0 or 100, sensitivity = module potentiometer; `LIGHT_DO_BRIGHT_IS_LOW` in `config.h` (DO is usually LOW when bright) |
| 3-colour lamp (3 separate LEDs) | D5 red / D6 second LED (`#FFFF00` channel; blue on this module) / D8 green | `LED_3COLOR` (capability `rgb_3color`): colours snap to `#FF0000`/`#FFFF00`/`#00FF00`, one LED at a time; the UI labels `#FFFF00` "Xanh dương"; auto light = the D6 LED at 15 % |
| Buzzer module, low-level trigger | D7 (GPIO13), VCC on 3.3V | `BUZZER_ACTIVE_LOW` (room default true); not on D8: the module pulls its input up and D8 must be LOW at boot. `BUZZER_PASSIVE` for a passive one |
| HY-SRF05 | RX (GPIO3) TRIG / TX (GPIO1) ECHO | ECHO through a 5V to 3.3V divider; ECHO must be on TX (the USB-UART holds RX high through 470 ohm); shares the serial log, see below |

- **Serial log vs SRF05**: the log (WiFi/MQTT connect, 115200 baud) is printed for the first seconds after boot, until 5 s after the first MQTT connect (hard cap 60 s), then `Serial.end()` and TX/RX become the SRF05 pins. Boot ROM messages at 74880 baud are normal garbage. To debug, flash `pio run -e esp8266room_debug -t upload`: the log stays forever and the SRF05 is disabled (device announces no `presence` capability). While uploading firmware, disconnect the SRF05 wires from TX/RX if the upload fails (the USB-UART drives the same pins).
- **Power**: 5 V 1-2 A phone charger on the USB port or VIN is enough (LCD, MQ-2 heater ~150 mA, relay coil, SRF05, LED, buzzer). Common GND everywhere.
- **Presence alert**: the room still raises "presence" events/alerts; mute it in Settings -> alert rules if it is annoying in a bedroom.
- **Network**: the ESP8266 has one core, so a connect attempt blocks the loop (worst case about 6 s plain MQTT: TCP connect + CONNACK wait; about 9 s with TLS: plus the handshake). Attempts back off 5/10/30/60 s and are never started when `gas_raw` >= 80 % of the threshold; during an active gas alarm only one attempt per minute is made (buzzer/fan/LCD are already on) so the alert still reaches the server. Use plain MQTT (`MQTT_USE_TLS 0`) on the LAN; TLS (BearSSL, ISRG Root X1, needs NTP and ~22 KB free heap) is supported but not recommended for a safety node.
- **Config storage**: LittleFS (`/cfg.json`), the NVS equivalent.
- **Setup**: copy `firmware/include/secrets.example.h` to `secrets.h` (`DEVICE_ID` defaults to `room-01`). In `infra/.env` set `MQTT_DEVICE_USER=room-01` (the broker has one device user, so the ESP32 `esp32-01` cannot connect at the same time) and recreate the mosquitto container. Run the new Alembic migration (device capabilities) before starting the backend. Flash: `cd firmware && pio run -e esp8266room -t upload`.

## Run the infrastructure
Create `infra/.env` with these variables (never commit it):

| Variable | Notes |
|---|---|
| `MQTT_BACKEND_USER` | must be `backend` (matches `infra/mosquitto/acl`) |
| `MQTT_BACKEND_PASSWORD` | |
| `MQTT_DEVICE_USER` | must equal the device id, `esp32-01` |
| `MQTT_DEVICE_PASSWORD` | |
| `MQTT_BIND` | `0.0.0.0` so the ESP32 on the LAN can connect; `127.0.0.1` for local-only |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | |
| `POSTGRES_PORT` | optional, default 5432 (bound to 127.0.0.1) |

```bash
cd infra
docker compose up -d
docker compose exec mosquitto mosquitto_sub -u backend -P <pw> -t 'home/#' -v   # watch all traffic
```

## Backend (FastAPI)
Create `backend/.env` (never commit it):

| Variable | Notes |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://<user>:<pw>@localhost:5432/smarthome` |
| `MQTT_HOST`, `MQTT_PORT` | default `localhost`, `1883` |
| `MQTT_BACKEND_USER`, `MQTT_BACKEND_PASSWORD` | same as in `infra/.env` |
| `JWT_SECRET` | at least 32 random characters (`python3 -c "import secrets;print(secrets.token_urlsafe(48))"`) |
| `JWT_EXPIRE_MINUTES` | optional, default 720 |
| `CORS_ORIGINS` | optional JSON list, default `["http://localhost:5173"]` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | optional; alerts are sent to Telegram only when both are set |
| `ALERT_COOLDOWN_S` | optional, default 300: no new notification for a kind that resolved this recently |
| `TIMEZONE` | optional, default `Asia/Ho_Chi_Minh` (times in notifications) |
| `RETENTION_ENABLED` | optional, default `true`; periodic cleanup + hourly aggregation (not run when tests inject a publisher) |
| `RETENTION_INTERVAL_S` | optional, default 3600 (min 10) |
| `RETENTION_READINGS_DAYS` | optional, default 30: raw readings kept this long |
| `RETENTION_HOURLY_DAYS` | optional, default 365: hourly aggregates (history `bucket=1h`/`1d` for older ranges) |
| `RETENTION_EVENTS_DAYS` | optional, default 90: commands, events and resolved alerts (open alerts never removed) |
| `LOGIN_MAX_FAILURES_USER`, `LOGIN_MAX_FAILURES_IP`, `LOGIN_WINDOW_S` | optional, defaults 5 / 20 / 900: failed `/auth/login` attempts per username and per client IP inside the sliding window before the API answers `429 too_many_attempts` (with `Retry-After`). In-memory, per process; checked before the password hash is computed. A successful login clears the username counter |

Telegram setup: create a bot with @BotFather (gives the token), send any message to the bot, then open
`https://api.telegram.org/bot<token>/getUpdates` and copy `message.chat.id`. Restart the backend, then use
"Gửi thử Telegram" on the Cảnh báo page.

```bash
cd backend
uv sync
uv run alembic upgrade head                                  # create / migrate tables
uv run python -m app.cli create-user admin --role admin      # prompts for the password
uv run uvicorn app.main:create_app --factory --reload        # http://localhost:8000/docs
```

API (all under `/api`, JWT bearer auth except `/health` and `/auth/login`):
`POST /auth/login`, `GET /auth/me`, `GET /devices`, `GET /devices/{id}`,
`GET /devices/{id}/readings?from=&to=&bucket=raw|1m|5m|15m|1h|1d`, `GET /devices/{id}/events`,
`GET /devices/{id}/commands`, `POST /devices/{id}/commands/{door|relay|rgb|buzzer}` (admin only),
`GET /alerts?status=open|resolved|all`, `POST /alerts/{id}/ack` (admin), `POST /alerts/test-notification` (admin),
`GET /alert-rules`, `PUT /alert-rules/{kind}` (admin),
`GET /devices/{id}/config`, `PUT /devices/{id}/config` (admin; full object, published retained on `home/{id}/config`),
`WS /ws?token=<jwt>` (snapshot, then telemetry/state/event/status/command/alert messages).

Alerts: `gas_leak` (critical, from the device's gas alarm), `high_temp` (> 35 °C for 60 s), `high_humidity`
(> 85 % for 5 min, no Telegram by default), `device_offline` (LWT or 30 s without data), `presence` (someone at
the gate), `sensor_error`. One open alert per device and kind; it resolves by itself when the condition clears.

### Tests
Tests use a separate throwaway Postgres (`postgres-test`, port 5433, in-memory storage) and
`backend/.env.testing` containing:
```
DATABASE_URL=postgresql+asyncpg://test:test@localhost:5433/smarthome_test
```
```bash
docker compose -f infra/docker-compose.yml --profile test up -d postgres-test
cd backend && python3 ~/.claude/hooks/safe-test.py -- uv run pytest
```

## Production deploy (VPS + Docker Compose + Caddy + MQTTS)
Stack in `infra/docker-compose.prod.yml`: **Caddy** (HTTPS via Let's Encrypt, serves the frontend, proxies `/api` incl. WebSocket),
**backend**, **Mosquitto** (MQTTS on 8883 with the same certificate; plain 1883 only inside the compose network), **PostgreSQL**
(no published port). The dev compose file is unchanged.

1. **DNS**: create an `A` (and `AAAA`) record for your domain pointing at the VPS. It must resolve before the first start (Let's Encrypt validates it).
2. **Firewall**: allow inbound `80/tcp` (certificate issuance + redirect), `443/tcp` (web), `8883/tcp` (MQTTS) and SSH. Do not open 1883 or 5432.
3. Install Docker + Compose plugin on the VPS and copy the repo (without `.env` files, `node_modules`, `.venv`).
4. Create `infra/.env` on the VPS (never commit it; `chmod 600`):

| Variable | Notes |
|---|---|
| `DOMAIN` | e.g. `home.example.com` (also the MQTT host the ESP32 uses) |
| `ACME_EMAIL` | Let's Encrypt contact email |
| `MQTT_BACKEND_USER` / `MQTT_BACKEND_PASSWORD` | user must be `backend` |
| `MQTT_DEVICE_USER` / `MQTT_DEVICE_PASSWORD` | user must equal the device id (`esp32-01`); strong password |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | the password is embedded in `DATABASE_URL`, so use URL-safe characters only (letters, digits, `-` `.` `_` `~`), e.g. `openssl rand -hex 24`. `@ : / ? # %` break the URL |
| `JWT_SECRET` | at least 32 random characters |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ALERT_COOLDOWN_S`, `TIMEZONE`, `JWT_EXPIRE_MINUTES` | optional, as in the backend table |
| `RETENTION_*` | optional, as in the backend table |
| `LOGIN_MAX_FAILURES_USER`, `LOGIN_MAX_FAILURES_IP`, `LOGIN_WINDOW_S` | optional, login throttle (see backend table) |
| `CERT_CHECK_S` | optional, how often Mosquitto checks for a renewed certificate (default 21600) |

5. **First start** (the database schema must exist before the new backend starts, so migrate first):
```bash
cd infra
docker compose -f docker-compose.prod.yml up -d postgres                         # database only
docker compose -f docker-compose.prod.yml build                                  # backend + caddy/frontend images
docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head  # create tables
docker compose -f docker-compose.prod.yml run --rm backend python -m app.cli create-user admin --role admin
docker compose -f docker-compose.prod.yml up -d                                  # everything else
docker compose -f docker-compose.prod.yml logs -f caddy mosquitto                # watch certificate issuance
```
Mosquitto waits (up to ~5 min, then the restart policy retries) until Caddy has the certificate. Then open `https://<DOMAIN>` and log in.
6. **Certificate renewal**: Caddy renews automatically. `entrypoint.prod.sh` checks the certificate every `CERT_CHECK_S` seconds, copies the new one and sends SIGHUP to the broker (no restart). Verify with
`openssl s_client -connect <DOMAIN>:8883 -servername <DOMAIN> </dev/null | openssl x509 -noout -dates`. Caddy is pinned to Let's Encrypt only (`cert_issuer` in `infra/caddy/Caddyfile`), so the certificate path read by Mosquitto never changes (a ZeroSSL fallback would move it). Before installing a renewed pair, the entrypoint starts a throw-away broker on 127.0.0.1:18883 with it (the image has no `openssl`); a mismatching or unreadable pair is rejected and the old files stay. To verify reload on renewal: `docker compose -f docker-compose.prod.yml logs mosquitto | grep -i "certificate or key changed\|broker reloaded\|rejected"` after a renewal (Caddy logs `certificate obtained successfully`), or force a check with `CERT_CHECK_S=60` in `infra/.env`. Keep ports 80/443 reachable and never remove the `caddy_data` volume.

**Broker listeners** (`mosquitto.prod.conf`, `per_listener_settings true`): the public `8883` listener only knows the device user (`passwd.device`/`acl.device`); the internal `1883` listener (not published) only knows the `backend` user (`passwd.backend`/`acl.backend`). A leaked backend password therefore cannot be used from the Internet. Both files are regenerated from `infra/.env` and `infra/mosquitto/acl` on every container start (`docker compose -f docker-compose.prod.yml up -d --force-recreate mosquitto` after editing). The dev stack is unchanged (one listener).

**Login throttle and client IP**: the backend runs uvicorn with `--forwarded-allow-ips=*` so the throttle sees the real client IP from Caddy's `X-Forwarded-For`. This is only safe because port 8000 is not published; never add a `ports:` entry to the backend service.
7. **ESP32**: in `firmware/include/secrets.h` set `MQTT_HOST` = your domain (not an IP: the certificate is checked against the name), `MQTT_PORT 8883`, `MQTT_USE_TLS 1`, then reflash. The firmware validates the server against ISRG Root X1 (`firmware/include/isrg_root_ca.h`, valid until 2035) and waits for NTP time first. WiFi/MQTT(S) connecting runs in a separate FreeRTOS task on core 0 (3 s connect and handshake timeouts, retry back-off 5, 10, 30, then 60 s), so a slow or unreachable server never delays the main loop: sensors, gas alarm, buzzer, fan and LCD keep running at their normal rate. Messages queued while offline are dropped and the state is re-published after reconnecting. For LAN use keep `MQTT_USE_TLS 0`, port 1883 and the dev compose file.
8. **Simulator against production**: `uv run tools/simulator/simulator.py --host <DOMAIN> --tls --password <device-pw>` (port defaults to 8883).

**Backups** (PostgreSQL is the only state that matters):
```bash
cd infra
docker compose -f docker-compose.prod.yml exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > smarthome-$(date +%F).dump
```
Run it daily from cron and copy dumps off the VPS. Restore with `pg_restore` into a fresh database (see the PostgreSQL docs). **Update**: copy new code, then `docker compose -f docker-compose.prod.yml build`, run the migration (`run --rm backend alembic upgrade head`, with the old containers still serving), and only then `up -d`. Never start a new backend before its migration has run.

**Data retention** (backend task, hourly): raw readings 30 days; hourly aggregates 1 year, so history charts with `bucket=1h|1d` work for older ranges (finer buckets cover only the last 30 days); commands, events and resolved alerts 90 days. Aggregates are written before raw rows are purged.

**Roles**: `admin` sends commands and changes settings/rules; `viewer` is read-only (`python -m app.cli create-user <name> --role viewer`).

## Frontend (Vue 3)
```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 (backend must run on :8000; /api is proxied, incl. WebSocket)
npm run build      # type-check + production build into dist/
```
Pages: login, dashboard (sensors, alarms, device state, recent events), control (door, fan, RGB, buzzer;
admin only). Unit tests (vitest) run through the safe-test wrapper and need `frontend/.env.testing` with
`DB_CONNECTION=sqlite` and `DB_DATABASE=:memory:` (the wrapper requires a test-only DB target even though
these tests use no database):
```bash
cd frontend && python3 ~/.claude/hooks/safe-test.py -- npm test
```
