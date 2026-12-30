import asyncio
import uuid

from app.models import Command
from tests.conftest import create_device, ingest

URL = "/api/devices/esp32-01/commands/"


def device_replies(app, ok: bool = True, error: str | None = None):
    async def reply(topic: str, data: dict) -> None:
        device_id = topic.split("/")[1]
        await ingest(app, f"home/{device_id}/ack", {"id": data["id"], "ok": ok, "error": error})

    return reply


async def get_command(app, cmd_id: str) -> Command:
    async with app.state.db.sessionmaker() as s:
        return await s.get(Command, uuid.UUID(cmd_id))


async def test_command_round_trip(app, client, admin_headers, publisher):
    await create_device(app)
    publisher.on_publish = device_replies(app)
    r = await client.post(URL + "rgb", json={"color": "#00ff00", "brightness": 50}, headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"

    topic, sent = publisher.sent[0]
    assert topic == "home/esp32-01/cmd/rgb"
    assert sent == {"id": body["id"], "color": "#00ff00", "brightness": 50}

    cmd = await get_command(app, body["id"])
    assert cmd.status == "ok" and cmd.acked_at is not None and cmd.user_id == 1

    history = await client.get("/api/devices/esp32-01/commands", headers=admin_headers)
    assert history.json()[0]["username"] == "admin"


async def test_optional_fields_are_not_sent(app, client, admin_headers, publisher):
    await create_device(app)
    publisher.on_publish = device_replies(app)
    await client.post(URL + "rgb", json={"color": "#112233"}, headers=admin_headers)
    assert "brightness" not in publisher.sent[0][1]


async def test_device_rejection_is_409(app, client, admin_headers, publisher):
    await create_device(app)
    publisher.on_publish = device_replies(app, ok=False, error="gas_alarm_active")
    r = await client.post(URL + "relay", json={"on": False}, headers=admin_headers)
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["status"] == "failed" and detail["error"] == "gas_alarm_active"
    assert (await get_command(app, detail["id"])).status == "failed"


async def test_timeout_then_late_ack(app, client, admin_headers, publisher):
    await create_device(app)
    r = await client.post(URL + "door", json={"action": "open"}, headers=admin_headers)
    assert r.status_code == 504
    cmd_id = r.json()["detail"]["id"]
    assert (await get_command(app, cmd_id)).status == "timeout"

    await ingest(app, "home/esp32-01/ack", {"id": cmd_id, "ok": True, "error": None})
    assert (await get_command(app, cmd_id)).status == "ok"  # the real outcome is still recorded


async def test_offline_or_unknown_device(app, client, admin_headers, publisher):
    await create_device(app, online=False)
    r = await client.post(URL + "relay", json={"on": True}, headers=admin_headers)
    assert r.status_code == 409 and r.json()["detail"] == "device_offline"
    r = await client.post("/api/devices/nope/commands/relay", json={"on": True}, headers=admin_headers)
    assert r.status_code == 404
    assert publisher.sent == []


async def test_mqtt_down_is_503(app, client, admin_headers, publisher):
    await create_device(app)
    publisher.connected = False
    r = await client.post(URL + "relay", json={"on": True}, headers=admin_headers)
    assert r.status_code == 503


async def test_invalid_command_bodies(app, client, admin_headers, publisher):
    await create_device(app)
    cases = [
        ("rgb", {"color": "green"}),
        ("rgb", {"color": "#00ff00", "brightness": 101}),
        ("door", {"action": "explode"}),
        ("relay", {"on": "yes"}),
        ("relay", {"on": True, "id": "spoofed"}),  # extra fields (incl. id) are refused
        ("buzzer", {}),
    ]
    for actuator, body in cases:
        r = await client.post(URL + actuator, json=body, headers=admin_headers)
        assert r.status_code == 422, (actuator, body, r.text)
    r = await client.post(URL + "toaster", json={"on": True}, headers=admin_headers)
    assert r.status_code == 422
    assert publisher.sent == []


async def test_concurrent_commands_get_their_own_acks(app, client, admin_headers, publisher):
    await create_device(app)

    async def reply_in_reverse(topic: str, data: dict) -> None:
        async def later():
            await asyncio.sleep(0.05 if data.get("on") else 0.01)
            await ingest(
                app, "home/esp32-01/ack", {"id": data["id"], "ok": bool(data.get("on")), "error": None}
            )

        asyncio.get_running_loop().create_task(later())

    publisher.on_publish = reply_in_reverse
    on, off = await asyncio.gather(
        client.post(URL + "relay", json={"on": True}, headers=admin_headers),
        client.post(URL + "buzzer", json={"on": False}, headers=admin_headers),
    )
    assert on.status_code == 200 and off.status_code == 409
