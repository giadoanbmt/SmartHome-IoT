from sqlalchemy import func, select

from app.models import Command, Device
from tests.conftest import create_device, ingest

ROOM_STATE = {
    "variant": "room",
    "capabilities": ["light_digital", "rgb", "relay", "buzzer", "lcd"],
    "relay": False,
    "rgb": "#FF8C1A",
    "rgb_brightness": 15,
    "buzzer": False,
    "gas_alarm": False,
    "presence": False,
    "yard_light": True,
    "auto_light": True,
    "config_version": 0,
}
OLD_STATE = {
    "door": "closed",
    "door_angle": 0,
    "relay": False,
    "rgb": "#FF8800",
    "rgb_brightness": 80,
    "buzzer": False,
    "gas_alarm": False,
    "presence": False,
}
FULL_HOME = ["door", "presence", "light_analog", "rgb", "relay", "buzzer", "lcd"]


async def get_device(app, device_id):
    async with app.state.db.sessionmaker() as s:
        return await s.get(Device, device_id)


async def test_room_state_without_door_is_stored(app, client, viewer_headers):
    await ingest(app, "home/room-01/state", ROOM_STATE)
    await ingest(
        app,
        "home/room-01/telemetry",
        {"gas_raw": 100, "light_raw": 4095, "light_pct": 100, "distance_cm": None},
    )
    d = await get_device(app, "room-01")
    assert d.variant == "room" and d.capabilities == ROOM_STATE["capabilities"]
    assert "door" not in d.last_state and "door_angle" not in d.last_state
    assert d.last_telemetry["distance_cm"] is None

    r = await client.get("/api/devices/room-01", headers=viewer_headers)
    body = r.json()
    assert body["variant"] == "room" and body["capabilities"] == ROOM_STATE["capabilities"]
    assert "door" not in body["state"]


async def test_old_state_keeps_unknown_caps_and_full_home_default(app, client, viewer_headers):
    await ingest(app, "home/esp32-01/state", OLD_STATE)
    d = await get_device(app, "esp32-01")
    assert d.variant is None and d.capabilities is None and d.last_state["door"] == "closed"
    body = (await client.get("/api/devices/esp32-01", headers=viewer_headers)).json()
    assert body["variant"] is None and body["capabilities"] == FULL_HOME


async def test_state_without_caps_does_not_clear_them(app):
    await ingest(app, "home/room-01/state", ROOM_STATE)
    await ingest(
        app,
        "home/room-01/state",
        {k: v for k, v in ROOM_STATE.items() if k not in ("variant", "capabilities")},
    )
    d = await get_device(app, "room-01")
    assert d.variant == "room" and d.capabilities == ROOM_STATE["capabilities"]


async def test_unknown_capability_is_accepted(app):
    await ingest(app, "home/room-01/state", {**ROOM_STATE, "capabilities": ["rgb", "hologram"]})
    assert (await get_device(app, "room-01")).capabilities == ["rgb", "hologram"]


async def test_door_command_rejected_without_capability(app, client, admin_headers, publisher):
    await ingest(app, "home/room-01/state", ROOM_STATE)
    await ingest(app, "home/room-01/status", "online")
    r = await client.post(
        "/api/devices/room-01/commands/door", json={"action": "open"}, headers=admin_headers
    )
    assert r.status_code == 409 and r.json()["detail"] == "unsupported_actuator"
    assert publisher.sent == []
    async with app.state.db.sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Command)) == 0


async def test_supported_actuator_and_unknown_caps_still_work(app, client, admin_headers, publisher):
    async def reply(topic: str, data: dict) -> None:
        await ingest(app, f"home/{topic.split('/')[1]}/ack", {"id": data["id"], "ok": True})

    publisher.on_publish = reply
    await ingest(app, "home/room-01/state", ROOM_STATE)
    await ingest(app, "home/room-01/status", "online")
    r = await client.post("/api/devices/room-01/commands/relay", json={"on": True}, headers=admin_headers)
    assert r.status_code == 200, r.text
    await create_device(app)  # caps NULL -> door allowed
    r = await client.post(
        "/api/devices/esp32-01/commands/door", json={"action": "open"}, headers=admin_headers
    )
    assert r.status_code == 200, r.text


async def test_unsupported_checked_before_offline(app, client, admin_headers):
    await ingest(app, "home/room-01/state", ROOM_STATE)
    await ingest(app, "home/room-01/status", "offline")
    r = await client.post(
        "/api/devices/room-01/commands/door", json={"action": "open"}, headers=admin_headers
    )
    assert r.json()["detail"] == "unsupported_actuator"
