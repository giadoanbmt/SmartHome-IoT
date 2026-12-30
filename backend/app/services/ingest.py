"""Turns uplink MQTT messages into DB rows, device snapshot updates and realtime hub messages."""

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Command, Device, DeviceEvent, Reading
from app.mqtt.contract import DEVICE_ID_RE, AckIn, EventIn, StateIn, TelemetryIn, resolve_ts
from app.services.alerts import AlertEngine
from app.services.commands import CommandService
from app.services.hub import Hub

log = logging.getLogger(__name__)

READING_FIELDS = ("temp_c", "humidity", "gas_raw", "light_raw", "light_pct", "distance_cm", "rssi")


class Ingestor:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        hub: Hub,
        commands: CommandService,
        alerts: AlertEngine | None = None,
    ):
        self._sm = sessionmaker
        self._hub = hub
        self._commands = commands
        self._alerts = alerts

    async def _feed_alerts(self, call: Callable[[AlertEngine], Awaitable[None]]) -> None:
        # Alert problems must never break ingest (the data itself is already stored).
        if self._alerts is None:
            return
        try:
            await call(self._alerts)
        except Exception:
            log.exception("alert engine failed")

    async def handle(self, topic: str, payload: bytes, retained: bool = False) -> None:
        parts = topic.split("/")
        if len(parts) != 3 or parts[0] != "home" or not DEVICE_ID_RE.match(parts[1]):
            return
        device_id, kind = parts[1], parts[2]
        handler = {
            "telemetry": self._telemetry,
            "state": self._state,
            "event": self._event,
            "ack": self._ack,
            "status": self._status,
        }.get(kind)
        if handler is None:  # e.g. our own retained `config`
            return
        if kind == "status":
            data: Any = payload.decode("utf-8", errors="replace").strip()
        else:
            if not payload:
                return
            try:
                data = json.loads(payload)
            except ValueError:
                log.warning("invalid JSON on %s", topic)
                return
        try:
            await handler(device_id, data, retained, datetime.now(UTC))
        except ValidationError as e:
            log.warning("payload on %s does not match the contract: %s", topic, e.errors(include_url=False))

    # ---- helpers ----

    @staticmethod
    async def _device(s: AsyncSession, device_id: str) -> Device:
        await s.execute(insert(Device).values(id=device_id, name=device_id).on_conflict_do_nothing())
        device = await s.get(Device, device_id, with_for_update=True)
        assert device is not None
        return device

    @staticmethod
    def _seen(device: Device, retained: bool, now: datetime) -> None:
        # A retained message may be old (replayed by the broker on our reconnect): not proof of life.
        if not retained:
            device.last_seen_at = now
            device.online = True

    def _emit(self, kind: str, device_id: str, data: dict[str, Any]) -> None:
        self._hub.publish({"type": kind, "device_id": device_id, "data": data})

    # ---- handlers ----

    async def _telemetry(self, device_id: str, data: Any, retained: bool, now: datetime) -> None:
        t = TelemetryIn.model_validate(data)
        ts = resolve_ts(t.ts, now)
        values = t.model_dump(exclude={"ts"})
        async with self._sm() as s, s.begin():
            device = await self._device(s, device_id)
            s.add(Reading(device_id=device_id, ts=ts, **{k: values[k] for k in READING_FIELDS}))
            device.last_telemetry = values
            device.telemetry_updated_at = ts
            was_online = device.online
            self._seen(device, retained, now)
        if not was_online and device.online:
            self._emit("status", device_id, {"online": True, "last_seen_at": now.isoformat()})
        self._emit("telemetry", device_id, {"ts": ts.isoformat(), **values})
        await self._feed_alerts(lambda a: a.on_telemetry(device_id, values, now))

    async def _state(self, device_id: str, data: Any, retained: bool, now: datetime) -> None:
        st = StateIn.model_validate(data)
        ts = resolve_ts(st.ts, now)
        values = st.model_dump(exclude={"ts"})
        if st.door is None:  # no `door` capability: keep the snapshot free of door fields
            values.pop("door"), values.pop("door_angle")
        for key in ("variant", "capabilities"):
            if values[key] is None:
                del values[key]
        async with self._sm() as s, s.begin():
            device = await self._device(s, device_id)
            if st.variant is not None:  # never cleared by a state that does not announce them
                device.variant = st.variant
            if st.capabilities is not None:
                device.capabilities = st.capabilities
            device.last_state = values
            device.state_updated_at = ts
            self._seen(device, retained, now)
        self._emit("state", device_id, {"ts": ts.isoformat(), **values})
        await self._feed_alerts(lambda a: a.on_state(device_id, values, now))

    async def _event(self, device_id: str, data: Any, retained: bool, now: datetime) -> None:
        ev = EventIn.model_validate(data)
        ts = resolve_ts(ev.ts, now)
        async with self._sm() as s, s.begin():
            device = await self._device(s, device_id)
            row = DeviceEvent(device_id=device_id, ts=ts, type=ev.type, value=ev.value, detail=ev.detail)
            s.add(row)
            self._seen(device, retained, now)
            await s.flush()
            event_id = row.id
        self._emit(
            "event",
            device_id,
            {"id": event_id, "ts": ts.isoformat(), "type": ev.type, "value": ev.value, "detail": ev.detail},
        )
        await self._feed_alerts(lambda a: a.on_event(device_id, ev.type, ev.value, ev.detail, now))

    async def _ack(self, device_id: str, data: Any, retained: bool, now: datetime) -> None:
        ack = AckIn.model_validate(data)
        if ack.id is None:
            return
        status = "ok" if ack.ok else "failed"
        async with self._sm() as s, s.begin():
            res = await s.execute(
                update(Command)
                .where(Command.id == ack.id, Command.device_id == device_id)  # a device can only ack its own
                .values(status=status, error=ack.error, acked_at=now)
                .returning(Command.id)
            )
            if res.scalar_one_or_none() is None:
                log.warning("ack for unknown command %s from %s", ack.id, device_id)
                return
        self._commands.resolve(ack.id, ack.ok, ack.error)
        self._emit("command", device_id, {"id": str(ack.id), "status": status, "error": ack.error})

    async def _status(self, device_id: str, text: Any, retained: bool, now: datetime) -> None:
        if text not in ("online", "offline"):
            return
        online = text == "online"
        async with self._sm() as s, s.begin():
            device = await self._device(s, device_id)
            changed = device.online != online
            device.online = online
            if not retained:
                device.last_seen_at = now
            last_seen = device.last_seen_at
        if changed:
            self._emit(
                "status",
                device_id,
                {"online": online, "last_seen_at": last_seen.isoformat() if last_seen else None},
            )
        await self._feed_alerts(lambda a: a.on_status(device_id, online, now))
