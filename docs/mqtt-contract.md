# MQTT Contract (v1)

Single source of truth for messages between the ESP32 firmware and the backend.
Firmware, backend and simulator MUST follow this file; change it first, then the code.

- Broker: Mosquitto, username/password auth + ACL (`infra/mosquitto/`). Transport: plain MQTT on 1883 for LAN/dev; in production (Internet) the device uses MQTTS on 8883 with the domain's Let's Encrypt certificate (server certificate validated against ISRG Root X1; same credentials, topics and payloads), and 1883 is reachable only inside the compose network (backend). Transport does not change any topic or payload.
- `{device_id}`: `esp32-01` (home node) or `room-01` (ESP8266 bedroom node, see Capabilities); always keep it in the topic. The broker has a single device user (`MQTT_DEVICE_USER` in `infra/.env`), so only one of the two ids can connect at a time unless multi-device broker support is added.
- Payloads: UTF-8 JSON unless noted. `ts` = Unix epoch **milliseconds** (ESP32 syncs via NTP).
  If `ts` is missing or before 2024-01-01, the backend uses its own receive time.
- QoS: the device publishes with QoS 0 (PubSubClient limitation); `state` and `status` are retained so the
  server can always reconcile. Server → device messages and device subscriptions use QoS 1.
- Events published while the device is offline are lost; the backend must also derive alarm/presence from `state`.

## Device → Server

| Topic | Retained | When |
|---|---|---|
| `home/{device_id}/telemetry` | no | every `telemetry_interval_ms` (default 2000) |
| `home/{device_id}/state` | yes | on every actuator/mode change + every 30 s |
| `home/{device_id}/event` | no | on discrete events |
| `home/{device_id}/ack` | no | after processing each command |
| `home/{device_id}/status` | yes | `"online"` on connect; LWT `"offline"` (plain string, not JSON) |

### telemetry
```json
{"ts":1766140000000,"temp_c":28.5,"humidity":65,"gas_raw":420,"light_raw":3100,"light_pct":24,
 "distance_cm":85.2,"gas_warmup":false,"rssi":-61,"uptime_s":3600}
```
- `temp_c`/`humidity`: last valid DHT11 read (read every 5 s); `null` if sensor failed.
- `gas_raw`, `light_raw`: ESP32 ADC 0–4095 (the ESP8266's 10-bit ADC is scaled to the same range, so thresholds are comparable). `light_pct`: 0 = dark, 100 = bright.
- `distance_cm`: HY-SRF05 median of 3 pings; `null` if out of range (> 400 cm / timeout).
- `gas_warmup`: true during the first 120 s after boot; gas alarms are suppressed meanwhile.

### state
```json
{"ts":1766140000000,"door":"closed","door_angle":0,"relay":false,"rgb":"#FF8800","rgb_brightness":80,
 "buzzer":false,"gas_alarm":false,"presence":false,"yard_light":false,"auto_light":true,"config_version":3}
```
- `door`: `open` | `closed` | `moving`.
- `relay`: ventilation fan (see Decisions below).
- `rgb`/`rgb_brightness`: the user-chosen colour. While `yard_light` is true the LED physically shows white at 100 %.
- `buzzer`: true while the buzzer is sounding (alarm not silenced, or manual test).
- `variant` (optional): `"home"` (ESP32) or `"room"` (ESP8266 bedroom). Free string, max 32 chars.
- `capabilities` (optional): see Capabilities below. `door`/`door_angle` are omitted when the device has no `door` capability.
- `yard_light`: the auto-light is on. Home: white 100 % at the gate. Room: a warm dim night light (the field name is unchanged).

### Capabilities (backward compatible)
Published inside the retained `state` message (no extra topic, no ACL change). Both fields are optional: a device that does not send
them (old firmware) is treated as the full home set, so nothing changes for existing devices.

| Capability | Meaning |
|---|---|
| `door` | servo door/gate: `cmd/door`, `state.door*`, config `auto_open_gate` |
| `presence` | distance sensor and presence events/config (`presence_distance_cm`). Room: absent when the SRF05 is disabled (debug build) |
| `light_analog` | `light_pct` 0–100 from an analog LDR (threshold `light_threshold_pct` is meaningful) |
| `light_digital` | light module with only a digital output: `light_pct` is 0 or 100, `light_raw` is 0 or 4095, the threshold is set by the module's potentiometer (`light_threshold_pct` is ignored) |
| `rgb`, `relay`, `buzzer`, `lcd` | the corresponding actuator/display exists |
| `rgb_3color` | with `rgb`: the lamp is a 3-LED module (red, yellow, green), not an RGB LED. `cmd/rgb` still takes any `#RRGGBB`; the device snaps it to the nearest of `#FF0000` / `#FFFF00` / `#00FF00` by hue (`#000000` = off, greys/white = yellow) and `state.rgb` reports the snapped colour. The night light is yellow. The UI may show a channel under the LED colour actually fitted (room-01: the `#FFFF00` LED on D6 is blue, shown as "Xanh dương") |

`gas` and `dht` are always present. Full home set = `door, presence, light_analog, rgb, relay, buzzer, lcd`.
Room set = `presence, light_digital, rgb, relay, buzzer, lcd, rgb_3color`. Unknown capability strings are stored and ignored.
The backend stores `variant`/`capabilities` on the device, exposes them in the device API, and rejects a command whose actuator capability the
device lacks with HTTP 409 `unsupported_actuator` (nothing is published). A device that never announced capabilities accepts every command.
A room device that receives `cmd/door` anyway acks `unknown_command`.

### event
```json
{"ts":1766140000000,"type":"gas_alarm","value":1850}
```
`type` ∈ `boot`, `gas_alarm`, `gas_clear`, `presence_detected`, `presence_cleared`, `sensor_error`, `config_rejected`
(`value` = related reading, `detail` = optional string, e.g. which sensor failed).

### ack
```json
{"id":"7b1c…","ok":true,"error":null}
```
Error codes: `invalid_json`, `invalid_action`, `invalid_on`, `invalid_color`, `unknown_command`,
`gas_alarm_active` (turning the fan off is refused while a gas alarm is active and `auto_fan_on_gas` is true).

## Server → Device

| Topic | Retained | Payload |
|---|---|---|
| `home/{device_id}/cmd/door` | no | `{"id":"<uuid>","action":"open"\|"close"}` |
| `home/{device_id}/cmd/relay` | no | `{"id":"<uuid>","on":true}` |
| `home/{device_id}/cmd/rgb` | no | `{"id":"<uuid>","color":"#RRGGBB","brightness":0-100}` |
| `home/{device_id}/cmd/buzzer` | no | `{"id":"<uuid>","on":false}` silences the alarm until gas clears; `"on":true` = manual test |
| `home/{device_id}/config` | yes | full config object below |

The UI must never assume a command succeeded: it shows the new value only after `state` reflects it
(and shows an error if `ack.ok=false` or no ack within 5 s).

### config (retained, always the full object)
```json
{"version":3,"gas_threshold":1500,"gas_hysteresis":200,"auto_light":true,"light_threshold_pct":25,
 "auto_fan_on_gas":true,"presence_distance_cm":30,"auto_open_gate":false,"telemetry_interval_ms":2000}
```
The backend must validate a config before publishing it, since a retained bad config is re-rejected on every reconnect.
An empty payload (clearing the retained message) is ignored. Missing fields keep their current value; an invalid value rejects the whole message (`event config_rejected`, `detail` = reason).
Firmware stores the last config in NVS so it works offline after reboot, and echoes `version` in `state.config_version`.
The backend always publishes the full object with `version` = max(last sent, last reported by the device) + 1, so versions keep increasing even if the server DB is rebuilt.

## Edge (firmware-only) rules — must work without the server
1. Gas: after warm-up, `gas_raw >= gas_threshold` → buzzer ON, fan relay ON (if `auto_fan_on_gas`), LCD alert, `event gas_alarm`.
   Clears when `gas_raw < gas_threshold - gas_hysteresis` → `event gas_clear`, buzzer OFF.
2. Light: if `auto_light`, `light_pct < light_threshold_pct` → RGB LED white (yard light); restore previous colour when bright (+5 % hysteresis).
3. Presence: `distance_cm < presence_distance_cm` for 3 consecutive reads → `event presence_detected`.
   The state clears after 3 consecutive reads farther than `presence_distance_cm + 10` on the home node or
   `presence_distance_cm + 3` on the room node. The home door opens automatically only if `auto_open_gate` is true
   (default **false**, for security), and an auto-opened door closes 5 s after `presence_cleared`.
4. LCD 1602 rotates: line 1 temp/humidity, line 2 gas/door status; alert text overrides when an alarm is active.

## Decisions
- HY-SRF05 = gate presence sensor (not water level).
- Relay = ventilation fan (so it can be used during a gas alarm); RGB LED doubles as the yard light for auto-light.
- Single ESP32, but `device_id` stays in topics and DB so more nodes can be added later.
- ESP8266 smart-room variant (2026-12-20): same contract minus door/gate, digital light, warm night light, capabilities announced in `state`. On the ESP8266 the SRF05 shares TX/RX with the serial log (log only during the first seconds after boot).
