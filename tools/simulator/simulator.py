# /// script
# requires-python = ">=3.11"
# dependencies = ["paho-mqtt>=2.1"]
# ///
"""Fake ESP32 (home) or ESP8266 (room) node that speaks docs/mqtt-contract.md, without hardware.

Run:  uv run tools/simulator/simulator.py --password <device-password>
      uv run tools/simulator/simulator.py --variant room --password <pw> [--no-presence]
Type commands on stdin to inject conditions (type `help`).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import threading
import time
from dataclasses import dataclass

import paho.mqtt.client as mqtt

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def snap3(color: str) -> str:
    """Room 3-LED lamp: nearest of red / yellow / green by hue (mirror of firmware snap3)."""
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    mx, mn = max(r, g, b), min(r, g, b)
    if mx == 0:
        return "#000000"
    if mx - mn < 40:
        return "#FFFF00"
    d = mx - mn
    if mx == r:
        h = 60 * (((g - b) / d) % 6)
    elif mx == g:
        h = 60 * ((b - r) / d + 2)
    else:
        h = 60 * ((r - g) / d + 4)
    if h >= 240 or h < 30:
        return "#FF0000"
    return "#FFFF00" if h < 90 else "#00FF00"


@dataclass
class Config:
    version: int = 0
    gas_threshold: int = 1500
    gas_hysteresis: int = 200
    auto_light: bool = True
    light_threshold_pct: int = 25
    auto_fan_on_gas: bool = True
    presence_distance_cm: float = 30
    auto_open_gate: bool = False
    telemetry_interval_ms: int = 2000

    RANGES = {
        "version": (int, 0, 2**32 - 1),
        "gas_threshold": (int, 100, 4095),
        "gas_hysteresis": (int, 0, 4095),
        "light_threshold_pct": (int, 0, 100),
        "presence_distance_cm": (float, 2, 400),
        "telemetry_interval_ms": (int, 500, 60000),
        "auto_light": (bool, None, None),
        "auto_fan_on_gas": (bool, None, None),
        "auto_open_gate": (bool, None, None),
    }

    def merged(self, data: object) -> "Config":
        """Same rules as firmware configFromJson: missing keys keep value, any bad value rejects all."""
        if not isinstance(data, dict):
            raise ValueError("not_an_object")
        new = Config(**{k: getattr(self, k) for k in self.RANGES})
        for key, (typ, lo, hi) in self.RANGES.items():
            if key not in data or data[key] is None:
                continue
            v = data[key]
            if typ is bool:
                if not isinstance(v, bool):
                    raise ValueError(f"bad_type:{key}")
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or (typ is int and v != int(v)):
                raise ValueError(f"bad_type:{key}")
            elif not lo <= v <= hi:
                raise ValueError(f"out_of_range:{key}")
            setattr(new, key, typ(v))
        if new.gas_hysteresis >= new.gas_threshold:
            raise ValueError("gas_hysteresis_ge_threshold")
        return new

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.RANGES}


class Device:
    def __init__(self, args: argparse.Namespace):
        self.id = args.device_id
        self.variant = args.variant
        room = self.variant == "room"
        self.has_door = not room
        self.has_presence = not (room and args.no_presence)
        self.light_digital = room
        self.caps = (
            [c for c in FULL_HOME_CAPS if c != "presence" or self.has_presence]
            if not room
            else (["presence"] if self.has_presence else [])
            + ["light_digital", "rgb", "relay", "buzzer", "lcd", "rgb_3color"]
        )
        self.base = f"home/{self.id}/"
        self.warmup_s = args.warmup
        self.boot = time.monotonic()
        self.cfg = Config()
        self.lock = threading.RLock()
        # readings
        self.temp, self.hum = 28.0, 60.0
        self.dht_ok = True
        self.gas = 350
        self.light = 100 if self.light_digital else 70
        self.distance: float | None = 150.0 if self.has_presence else None
        # state
        self.door = "closed"
        self.door_target_open = False
        self.door_done_at = 0.0
        self.relay = False
        self.relay_before_alarm = False
        self.rgb, self.rgb_brightness = ("#FFFF00", 0) if room else ("#FF8800", 80)  # room lamp off by default
        self.yard_light = False
        self.gas_alarm = False
        self.buzzer_silenced = False
        self.buzzer_manual = False
        self.presence = False
        self.near_count = self.far_count = 0
        self.gate_auto_opened = False
        self.gate_close_at = 0.0
        self.state_pending = True
        self.last_state = self.last_telemetry = 0.0
        self.boot_reported = False

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.id)
        self.client.username_pw_set(self.id, args.password)
        self.client.will_set(self.base + "status", "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(1, 5)
        self.host, self.port = args.host, args.port
        if args.tls:  # validates the server certificate (system CAs, or --cafile)
            self.client.tls_set(ca_certs=args.cafile)

    # ---------- helpers ----------
    @property
    def warming_up(self) -> bool:
        return time.monotonic() - self.boot < self.warmup_s

    @property
    def buzzer(self) -> bool:
        return self.buzzer_manual or (self.gas_alarm and not self.buzzer_silenced)

    def pub(self, sub: str, payload: dict | str, retain: bool = False) -> None:
        data = payload if isinstance(payload, str) else json.dumps(payload)
        self.client.publish(self.base + sub, data, qos=0, retain=retain)

    def event(self, type_: str, value: float | None = None, detail: str | None = None) -> None:
        e: dict = {"ts": int(time.time() * 1000), "type": type_}
        if value is not None:
            e["value"] = round(value, 1)
        if detail:
            e["detail"] = detail
        print(f"  event: {e}")
        self.pub("event", e)

    def changed(self) -> None:
        self.state_pending = True

    def state(self) -> dict:
        rgb, brightness = self.rgb, self.rgb_brightness
        if self.variant == "room" and self.yard_light:  # night light shows as warm and dim
            rgb, brightness = NIGHT_LIGHT_RGB, NIGHT_LIGHT_BRIGHTNESS
        door = (
            {"door": self.door, "door_angle": 90 if self.door_target_open else 0} if self.has_door else {}
        )
        return {
            "ts": int(time.time() * 1000),
            "variant": self.variant,
            "capabilities": self.caps,
            **door,
            "relay": self.relay,
            "rgb": rgb,
            "rgb_brightness": brightness,
            "buzzer": self.buzzer,
            "gas_alarm": self.gas_alarm,
            "presence": self.presence,
            "yard_light": self.yard_light,
            "auto_light": self.cfg.auto_light,
            "config_version": self.cfg.version,
        }

    def telemetry(self) -> dict:
        return {
            "ts": int(time.time() * 1000),
            "temp_c": round(self.temp, 1) if self.dht_ok else None,
            "humidity": round(self.hum) if self.dht_ok else None,
            "gas_raw": int(self.gas),
            "light_raw": (4095 if self.light >= 50 else 0) if self.light_digital else int(self.light * 4095 / 100),
            "light_pct": (100 if self.light >= 50 else 0) if self.light_digital else int(self.light),
            "distance_cm": None if self.distance is None else round(self.distance, 1),
            "gas_warmup": self.warming_up,
            "rssi": random.randint(-70, -50),
            "uptime_s": int(time.monotonic() - self.boot),
        }

    # ---------- MQTT ----------
    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"connect failed: {reason_code}")
            return
        print(f"connected to {self.host}:{self.port} as {self.id}")
        client.publish(self.base + "status", "online", qos=1, retain=True)
        client.subscribe([(self.base + "cmd/#", 1), (self.base + "config", 1)])
        self.changed()

    def on_message(self, client, userdata, msg):
        sub = msg.topic.removeprefix(self.base)
        try:
            doc = json.loads(msg.payload)
            bad_json = False
        except ValueError:
            doc, bad_json = {}, True
        with self.lock:
            if sub == "config":
                if not msg.payload:  # retained message cleared
                    return
                if bad_json:
                    self.event("config_rejected", detail="invalid_json")
                    return
                try:
                    self.cfg = self.cfg.merged(doc)
                    print(f"  config applied: {self.cfg.to_dict()}")
                    self.changed()
                except ValueError as e:
                    self.event("config_rejected", detail=str(e))
                return
            if not sub.startswith("cmd/"):
                return
            err = "invalid_json" if bad_json or not isinstance(doc, dict) else self.command(sub[4:], doc)
            cmd_id = doc.get("id") if isinstance(doc, dict) else None
            ack = {"id": cmd_id, "ok": err is None, "error": err}
            print(f"  {sub} {doc} -> ack {ack}")
            self.pub("ack", ack)

    def command(self, actuator: str, doc: dict) -> str | None:
        if actuator == "door":
            if not self.has_door:
                return "unknown_command"
            action = doc.get("action")
            if action not in ("open", "close"):
                return "invalid_action"
            self.move_door(action == "open")
            self.gate_auto_opened, self.gate_close_at = False, 0.0
            return None
        if actuator == "relay":
            on = doc.get("on")
            if not isinstance(on, bool):
                return "invalid_on"
            if not on and self.gas_alarm and self.cfg.auto_fan_on_gas:
                return "gas_alarm_active"
            self.relay = on
            self.changed()
            return None
        if actuator == "rgb":
            color = doc.get("color")
            if not isinstance(color, str) or not HEX_RE.match(color):
                return "invalid_color"
            self.rgb = snap3(color) if self.variant == "room" else color.upper()
            b = doc.get("brightness")
            if isinstance(b, int) and not isinstance(b, bool):
                self.rgb_brightness = max(0, min(100, b))
            self.changed()
            return None
        if actuator == "buzzer":
            on = doc.get("on")
            if not isinstance(on, bool):
                return "invalid_on"
            if on:
                self.buzzer_manual = True
            else:
                self.buzzer_manual = False
                if self.gas_alarm:
                    self.buzzer_silenced = True
            self.changed()
            return None
        return "unknown_command"

    # ---------- rules (mirror firmware/src/main.cpp) ----------
    def move_door(self, open_: bool) -> None:
        if self.door != "moving" and self.door_target_open == open_:
            return
        self.door_target_open = open_
        self.door = "moving"
        self.door_done_at = time.monotonic() + DOOR_MOVE_S
        self.changed()

    def eval_rules(self) -> None:
        now = time.monotonic()
        if self.door == "moving" and now >= self.door_done_at:
            self.door = "open" if self.door_target_open else "closed"
            self.changed()
        if self.gate_close_at and now >= self.gate_close_at:
            self.gate_close_at, self.gate_auto_opened = 0.0, False
            self.move_door(False)

        if not self.warming_up:
            c = self.cfg
            if not self.gas_alarm and self.gas >= c.gas_threshold:
                self.gas_alarm, self.buzzer_silenced = True, False
                self.relay_before_alarm = self.relay
                if c.auto_fan_on_gas:
                    self.relay = True
                self.event("gas_alarm", self.gas)
                self.changed()
            elif self.gas_alarm and self.gas < c.gas_threshold - c.gas_hysteresis:
                self.gas_alarm, self.buzzer_silenced = False, False
                if c.auto_fan_on_gas:
                    self.relay = self.relay_before_alarm
                self.event("gas_clear", self.gas)
                self.changed()

        want = self.yard_light
        if not self.cfg.auto_light:
            want = False
        elif not self.yard_light and self.light < self.cfg.light_threshold_pct:
            want = True
        elif self.yard_light and self.light > self.cfg.light_threshold_pct + LIGHT_HYSTERESIS_PCT:
            want = False
        if want != self.yard_light:
            self.yard_light = want
            self.changed()

        if not self.has_presence:
            return
        d, limit = self.distance, self.cfg.presence_distance_cm
        near = d is not None and d < limit
        far = d is None or d > limit + PRESENCE_CLEAR_MARGIN_CM
        if not self.presence:
            self.near_count = self.near_count + 1 if near else 0
            if self.near_count >= PRESENCE_CONSECUTIVE:
                self.presence, self.near_count, self.gate_close_at = True, 0, 0.0
                self.event("presence_detected", d)
                if self.cfg.auto_open_gate and self.has_door and not self.door_target_open:
                    self.gate_auto_opened = True
                    self.move_door(True)
                self.changed()
        else:
            self.far_count = self.far_count + 1 if far else 0
            if self.far_count >= PRESENCE_CONSECUTIVE:
                self.presence, self.far_count = False, 0
                self.event("presence_cleared", d)
                if self.gate_auto_opened:
                    self.gate_close_at = now + GATE_AUTO_CLOSE_S
                self.changed()

    def drift(self) -> None:
        self.temp += random.uniform(-0.05, 0.05)
        self.hum = min(95, max(20, self.hum + random.uniform(-0.2, 0.2)))
        self.gas = min(4095, max(0, self.gas + random.uniform(-8, 8)))
        if self.distance is not None:
            self.distance = max(2, self.distance + random.uniform(-0.5, 0.5))

    # ---------- main loop ----------
    def run(self) -> None:
        self.client.connect_async(self.host, self.port, keepalive=15)
        self.client.loop_start()
        threading.Thread(target=self.stdin_loop, daemon=True).start()
        try:
            while True:
                with self.lock:
                    now = time.monotonic()
                    self.drift()
                    self.eval_rules()
                    if self.client.is_connected():
                        if not self.boot_reported:
                            self.event("boot")
                            self.boot_reported = True
                        if self.state_pending or now - self.last_state >= 30:
                            self.pub("state", self.state(), retain=True)
                            self.state_pending, self.last_state = False, now
                        if now - self.last_telemetry >= self.cfg.telemetry_interval_ms / 1000:
                            self.pub("telemetry", self.telemetry())
                            self.last_telemetry = now
                time.sleep(0.3)
        except KeyboardInterrupt:
            pass
        finally:
            # A clean disconnect does not trigger the LWT, so announce offline ourselves.
            self.client.publish(self.base + "status", "offline", qos=1, retain=True).wait_for_publish(2)
            self.client.disconnect()
            self.client.loop_stop()

    def stdin_loop(self) -> None:
        print(HELP)
        for line in sys.stdin:
            parts = line.split()
            if not parts:
                continue
            cmd, rest = parts[0].lower(), parts[1:]
            try:
                with self.lock:
                    if cmd == "help":
                        print(HELP)
                    elif cmd == "gas":
                        self.gas = float(rest[0])
                    elif cmd == "light":
                        self.light = float(rest[0])
                        if self.light_digital:
                            self.light = 100 if self.light >= 50 else 0
                    elif cmd == "dark":
                        self.light = 0 if self.light_digital else 5
                    elif cmd == "bright":
                        self.light = 100 if self.light_digital else 80
                    elif cmd == "dist":
                        if not self.has_presence:
                            print("  presence sensor disabled (--no-presence)")
                        else:
                            self.distance = None if rest[0] == "none" else float(rest[0])
                    elif cmd == "near":
                        if self.has_presence:
                            self.distance = 10
                    elif cmd == "far":
                        if self.has_presence:
                            self.distance = 150
                    elif cmd == "temp":
                        self.temp = float(rest[0])
                        if len(rest) > 1:
                            self.hum = float(rest[1])
                    elif cmd == "dhtfail":
                        self.dht_ok = False
                        self.event("sensor_error", detail="dht11")
                    elif cmd == "dhtok":
                        self.dht_ok = True
                    elif cmd == "drop":
                        self.client._sock_close()  # abrupt close -> broker sends the LWT
                        print("  dropped connection")
                    elif cmd == "state":
                        print(json.dumps(self.state(), indent=2))
                        print(json.dumps(self.telemetry(), indent=2))
                    elif cmd == "quit":
                        os._exit(0)
                    else:
                        print("unknown command, type `help`")
            except (IndexError, ValueError):
                print("bad arguments, type `help`")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default=os.getenv("MQTT_HOST", "localhost"))
    p.add_argument("--tls", action="store_true", default=os.getenv("MQTT_TLS", "").lower() in ("1", "true"),
                   help="use MQTTS (certificate validated against system CAs); default port becomes 8883")
    p.add_argument("--cafile", default=os.getenv("MQTT_CAFILE"), help="CA bundle for --tls (default: system CAs)")
    p.add_argument("--port", type=int, default=None, help="default 1883, or 8883 with --tls (env MQTT_PORT)")
    p.add_argument("--variant", choices=["home", "room"], default="home",
                   help="home = ESP32 node (door, analog light); room = ESP8266 bedroom (no door, digital light)")
    p.add_argument("--no-presence", action="store_true", help="room variant only: SRF05 disabled (no presence capability)")
    p.add_argument("--device-id", default=os.getenv("MQTT_DEVICE_USER"),
                   help="default esp32-01 (home) or room-01 (room); env MQTT_DEVICE_USER")
    p.add_argument("--password", default=os.getenv("MQTT_DEVICE_PASSWORD"))
    p.add_argument("--warmup", type=float, default=10, help="gas sensor warm-up seconds (real device: 120)")
    args = p.parse_args()
    if args.port is None:
        args.port = int(os.getenv("MQTT_PORT", "8883" if args.tls else "1883"))
    if args.no_presence and args.variant != "room":
        p.error("--no-presence only applies to --variant room")
    if not args.device_id:
        args.device_id = "room-01" if args.variant == "room" else "esp32-01"
    if not args.password:
        p.error("--password or MQTT_DEVICE_PASSWORD is required")
    Device(args).run()


if __name__ == "__main__":
    main()
