import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.models import Command, Device, DeviceEvent, Reading
from tests.conftest import create_device, ingest

T = "home/esp32-01/"
STATE = {
    "door": "closed",
    "door_angle": 0,
    "relay": False,
    "rgb": "#FF8800",
    "rgb_brightness": 80,
    "buzzer": False,
    "gas_alarm": False,
    "presence": False,
    "yard_light": False,
    "auto_light": True,
    "config_version": 0,
}


def ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


async def count(app, model) -> int:
    async with app.state.db.sessionmaker() as s:
        return await s.scalar(select(func.count()).select_from(model))


async def device(app, device_id="esp32-01") -> Device | None:
    async with app.state.db.sessionmaker() as s:
        return await s.get(Device, device_id)


async def test_telemetry_creates_device_and_reading(app):
    ts = datetime.now(UTC) - timedelta(seconds=3)
    await ingest(
        app, T + "telemetry", {"ts": ms(ts), "temp_c": 28.5, "humidity": 65, "gas_raw": 420, "rssi": -60}
    )
    d = await device(app)
    assert d is not None and d.online and d.last_seen_at is not None
    assert d.last_telemetry["temp_c"] == 28.5
    async with app.state.db.sessionmaker() as s:
        r = await s.scalar(select(Reading))
    assert (r.temp_c, r.humidity, r.gas_raw, r.rssi) == (28.5, 65, 420, -60)
    assert abs((r.ts - ts).total_seconds()) < 0.01


async def test_unsynced_or_future_device_clock_uses_server_time(app):
    before = datetime.now(UTC)
    await ingest(app, T + "telemetry", {"ts": 5000, "temp_c": 20})  # 1970: NTP not synced
    await ingest(app, T + "telemetry", {"ts": ms(before + timedelta(days=1)), "temp_c": 21})
    async with app.state.db.sessionmaker() as s:
        tss = list(await s.scalars(select(Reading.ts)))
    assert len(tss) == 2
    assert all(before <= ts <= datetime.now(UTC) for ts in tss)


async def test_invalid_payloads_and_topics_are_ignored(app):
    await ingest(app, T + "telemetry", {"gas_raw": 99999})  # out of range
    await ingest(app, T + "telemetry", "not json")
    await ingest(app, T + "state", {"door": "ajar"})
    await ingest(app, T + "event", {"type": "self_destruct"})
    await ingest(app, "home/Bad Id!/telemetry", {"temp_c": 20})
    await ingest(app, "home/esp32-01/cmd/door", {"action": "open"})
    await ingest(app, T + "config", {"gas_threshold": 1500})  # our own retained config
    await ingest(app, "other/esp32-01/telemetry", {"temp_c": 20})
    assert await count(app, Reading) == 0
    assert await count(app, DeviceEvent) == 0
    assert await count(app, Device) == 0


async def test_state_and_status(app):
    await ingest(app, T + "state", STATE)
    d = await device(app)
    assert d.last_state["door"] == "closed" and d.online

    await ingest(app, T + "status", "offline")
    assert not (await device(app)).online
    await ingest(app, T + "status", "online")
    assert (await device(app)).online


async def test_retained_messages_are_not_proof_of_life(app):
    await create_device(app, online=False)
    await ingest(app, T + "state", STATE, retained=True)
    d = await device(app)
    assert d.last_state is not None
    assert not d.online and d.last_seen_at is None


async def test_event_is_stored(app):
    await ingest(app, T + "event", {"type": "gas_alarm", "value": 1850.4})
    async with app.state.db.sessionmaker() as s:
        ev = await s.scalar(select(DeviceEvent))
    assert (ev.type, ev.value) == ("gas_alarm", 1850.4)


async def test_device_cannot_ack_another_devices_command(app):
    await create_device(app, "esp32-01")
    await create_device(app, "esp32-02")
    cmd_id = uuid.uuid4()
    async with app.state.db.sessionmaker() as s, s.begin():
        s.add(Command(id=cmd_id, device_id="esp32-01", actuator="relay", payload={"on": True}))
    await ingest(app, "home/esp32-02/ack", {"id": str(cmd_id), "ok": True, "error": None})
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(Command, cmd_id)).status == "pending"
    await ingest(app, "home/esp32-01/ack", {"id": str(cmd_id), "ok": True, "error": None})
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(Command, cmd_id)).status == "ok"
