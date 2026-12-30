from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select

from app.models import Alert
from app.services.notifier import TelegramNotifier
from tests.conftest import create_device, ingest

T0 = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
STATE = {
    "door": "closed",
    "relay": False,
    "rgb": "#FF8800",
    "rgb_brightness": 80,
    "buzzer": False,
    "gas_alarm": False,
    "presence": False,
}


async def alerts(app, kind: str | None = None) -> list[Alert]:
    async with app.state.db.sessionmaker() as s:
        stmt = select(Alert).order_by(Alert.id)
        if kind:
            stmt = stmt.where(Alert.kind == kind)
        return list(await s.scalars(stmt))


async def test_gas_alarm_from_device_state(app, notifier):
    await ingest(app, "home/esp32-01/state", {**STATE, "gas_alarm": True, "buzzer": True})
    await ingest(app, "home/esp32-01/event", {"type": "gas_alarm", "value": 1850})  # same incident
    [a] = await alerts(app)
    assert (a.kind, a.severity, a.status, a.notified) == ("gas_leak", "critical", "active", True)
    assert (
        len(notifier.sent) == 1 and "rò rỉ khí gas" in notifier.sent[0] and "NGHIÊM TRỌNG" in notifier.sent[0]
    )

    await ingest(app, "home/esp32-01/state", STATE)
    [a] = await alerts(app)
    assert a.status == "resolved" and a.resolved_at is not None
    assert len(notifier.sent) == 2 and notifier.sent[1].startswith("✅")


async def test_high_temp_needs_duration_and_uses_hysteresis(app, notifier):
    await create_device(app)
    engine = app.state.alerts  # default: > 35 degC for 60 s, resolve below 33
    await engine.on_telemetry("esp32-01", {"temp_c": 36}, T0)
    await engine.on_telemetry("esp32-01", {"temp_c": 36.5}, T0 + timedelta(seconds=30))
    assert await alerts(app) == []
    await engine.on_telemetry("esp32-01", {"temp_c": 37}, T0 + timedelta(seconds=61))
    [a] = await alerts(app)
    assert a.kind == "high_temp" and a.value == 37 and "37.0°C" in a.message

    await engine.on_telemetry(
        "esp32-01", {"temp_c": 34}, T0 + timedelta(seconds=70)
    )  # inside hysteresis band
    assert (await alerts(app))[0].status == "active"
    await engine.on_telemetry("esp32-01", {"temp_c": 32.9}, T0 + timedelta(seconds=80))
    assert (await alerts(app))[0].status == "resolved"


async def test_short_spike_does_not_alert(app):
    await create_device(app)
    engine = app.state.alerts
    await engine.on_telemetry("esp32-01", {"temp_c": 40}, T0)
    await engine.on_telemetry("esp32-01", {"temp_c": 30}, T0 + timedelta(seconds=20))  # timer resets
    await engine.on_telemetry("esp32-01", {"temp_c": 40}, T0 + timedelta(seconds=70))
    assert await alerts(app) == []


async def test_cooldown_suppresses_repeat_notifications(app, notifier):
    await create_device(app)
    engine = app.state.alerts
    await engine.on_status("esp32-01", False, T0)
    await engine.on_status("esp32-01", True, T0 + timedelta(seconds=10))
    await engine.on_status("esp32-01", False, T0 + timedelta(seconds=20))  # flapping
    rows = await alerts(app, "device_offline")
    assert [a.notified for a in rows] == [True, False]
    await engine.on_status("esp32-01", True, T0 + timedelta(seconds=30))
    await engine.on_status("esp32-01", False, T0 + timedelta(minutes=10))  # after cooldown
    assert (await alerts(app, "device_offline"))[-1].notified is True
    # open + resolve of the notified alert, then the third open; the un-notified one resolves silently
    assert len(notifier.sent) == 3


async def test_silence_watchdog_and_recovery(app):
    await ingest(app, "home/esp32-01/telemetry", {"temp_c": 25})
    engine = app.state.alerts
    await engine.check_silence(datetime.now(UTC) + timedelta(seconds=10))
    assert await alerts(app) == []
    await engine.check_silence(datetime.now(UTC) + timedelta(seconds=31))
    [a] = await alerts(app)
    assert a.kind == "device_offline" and "30 giây" in a.message
    await ingest(app, "home/esp32-01/telemetry", {"temp_c": 25})
    assert (await alerts(app))[0].status == "resolved"


async def test_presence_and_sensor_error(app, notifier):
    await ingest(app, "home/esp32-01/event", {"type": "presence_detected", "value": 12})
    await ingest(app, "home/esp32-01/event", {"type": "sensor_error", "detail": "dht11"})
    kinds = {a.kind: a for a in await alerts(app)}
    assert kinds["presence"].severity == "info" and "12 cm" in kinds["presence"].message
    assert kinds["sensor_error"].notified is False  # not notified by default
    await ingest(app, "home/esp32-01/telemetry", {"temp_c": 26})
    await ingest(app, "home/esp32-01/event", {"type": "presence_cleared", "value": 150})
    assert {a.kind: a.status for a in await alerts(app)} == {
        "presence": "resolved",
        "sensor_error": "resolved",
    }
    assert len(notifier.sent) == 1  # presence opened; info alerts send no "resolved" message


async def test_acknowledge_flow(app, client, admin_headers, viewer_headers):
    await ingest(app, "home/esp32-01/state", {**STATE, "gas_alarm": True})
    [a] = await alerts(app)

    r = await client.post(f"/api/alerts/{a.id}/ack", headers=viewer_headers)
    assert r.status_code == 403
    r = await client.post(f"/api/alerts/{a.id}/ack", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "acknowledged" and r.json()["acknowledged_by"] == "admin"

    open_ = await client.get("/api/alerts", headers=viewer_headers)
    assert [x["id"] for x in open_.json()] == [a.id]

    await ingest(app, "home/esp32-01/state", STATE)  # condition clears
    assert (await client.get("/api/alerts", headers=viewer_headers)).json() == []
    resolved = (await client.get("/api/alerts?status=resolved", headers=viewer_headers)).json()
    assert resolved[0]["acknowledged_by"] == "admin" and resolved[0]["resolved_at"]

    assert (await client.post(f"/api/alerts/{a.id}/ack", headers=admin_headers)).status_code == 409
    assert (await client.post("/api/alerts/999/ack", headers=admin_headers)).status_code == 404


async def test_rules_api(app, client, admin_headers, viewer_headers):
    rules = (await client.get("/api/alert-rules", headers=viewer_headers)).json()
    assert {r["kind"] for r in rules} >= {"gas_leak", "high_temp", "device_offline"}

    url = "/api/alert-rules/high_temp"
    assert (await client.put(url, json={"threshold": 30}, headers=viewer_headers)).status_code == 403
    for body in (
        {"threshold": 500},
        {"threshold": None},
        {"duration_s": -1},
        {"bogus": 1},
        {"enabled": None},
    ):
        assert (await client.put(url, json=body, headers=admin_headers)).status_code == 422, body
    bad_kind = await client.put("/api/alert-rules/gas_leak", json={"threshold": 10}, headers=admin_headers)
    assert bad_kind.status_code == 422

    r = await client.put(url, json={"threshold": 30, "duration_s": 0}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["threshold"] == 30 and r.json()["hysteresis"] == 2

    await create_device(app)
    await app.state.alerts.on_telemetry("esp32-01", {"temp_c": 31}, T0)  # new threshold applies at once
    assert [a.kind for a in await alerts(app)] == ["high_temp"]

    await app.state.alerts.load_rules()  # persisted, survives a reload
    assert app.state.alerts.rules["high_temp"].threshold == 30

    await client.put("/api/alert-rules/presence", json={"enabled": False}, headers=admin_headers)
    await ingest(app, "home/esp32-01/event", {"type": "presence_detected", "value": 5})
    assert [a.kind for a in await alerts(app)] == ["high_temp"]


async def test_test_notification_endpoint(client, admin_headers, viewer_headers, notifier):
    url = "/api/alerts/test-notification"
    assert (await client.post(url, headers=viewer_headers)).status_code == 403
    r = await client.post(url, headers=admin_headers)
    assert r.json() == {"sent": True, "error": None}
    notifier.send_now_error = "http_401"
    assert (await client.post(url, headers=admin_headers)).json() == {"sent": False, "error": "http_401"}
    notifier.enabled = False
    assert (await client.post(url, headers=admin_headers)).status_code == 409


async def test_telegram_notifier_does_not_leak_token():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(401 if "badtoken" in str(request.url) else 200)

    ok = TelegramNotifier("123:goodtoken", "42", transport=httpx.MockTransport(handler))
    assert await ok.send_now("xin chào") is None
    assert calls[0].url.path == "/bot123:goodtoken/sendMessage"
    assert b'"chat_id":"42"' in calls[0].content

    bad = TelegramNotifier("123:badtoken", "42", transport=httpx.MockTransport(handler))
    error = await bad.send_now("x")
    assert error == "http_401" and "badtoken" not in error

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}")

    down = TelegramNotifier("123:secret", "42", transport=httpx.MockTransport(boom))
    error = await down.send_now("x")
    assert error == "network_ConnectError" and "secret" not in error
    assert not TelegramNotifier("", "42").enabled
    for n in (ok, bad, down):
        await n.aclose()
