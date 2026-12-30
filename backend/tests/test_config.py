from app.mqtt.contract import DEFAULT_DEVICE_CONFIG
from tests.conftest import create_device, ingest

URL = "/api/devices/esp32-01/config"
GOOD = {**DEFAULT_DEVICE_CONFIG.model_dump(), "gas_threshold": 1200, "auto_open_gate": True}
STATE = {
    "door": "closed",
    "relay": False,
    "rgb": "#FF8800",
    "rgb_brightness": 80,
    "buzzer": False,
    "gas_alarm": False,
    "presence": False,
}


async def test_defaults_until_first_save(app, client, viewer_headers):
    await create_device(app)
    r = (await client.get(URL, headers=viewer_headers)).json()
    assert r["is_default"] is True and r["synced"] is False
    assert r["config"]["gas_threshold"] == 1500 and r["config"]["version"] == 0
    assert (await client.get("/api/devices/nope/config", headers=viewer_headers)).status_code == 404


async def test_save_publishes_retained_then_device_confirms(
    app, client, admin_headers, viewer_headers, publisher
):
    await ingest(app, "home/esp32-01/state", {**STATE, "config_version": 4})  # device already has v4 in NVS
    r = await client.put(URL, json=GOOD, headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["config"]["version"] == 5 and body["synced"] is False and body["updated_by"] == "admin"
    assert publisher.retained["home/esp32-01/config"] == {"version": 5, **GOOD}

    await ingest(app, "home/esp32-01/state", {**STATE, "config_version": 5})
    r = (await client.get(URL, headers=viewer_headers)).json()
    assert r["synced"] is True and r["applied_version"] == 5 and r["rejected"] is None

    r = await client.put(URL, json={**GOOD, "telemetry_interval_ms": 5000}, headers=admin_headers)
    assert r.json()["config"]["version"] == 6


async def test_rejection_is_reported(app, client, admin_headers):
    await ingest(app, "home/esp32-01/state", STATE)
    await client.put(URL, json=GOOD, headers=admin_headers)
    await ingest(
        app, "home/esp32-01/event", {"type": "config_rejected", "detail": "out_of_range:gas_threshold"}
    )
    r = (await client.get(URL, headers=admin_headers)).json()
    assert r["synced"] is False and r["rejected"]["detail"] == "out_of_range:gas_threshold"


async def test_validation_and_permissions(app, client, admin_headers, viewer_headers, publisher):
    await create_device(app)
    assert (await client.put(URL, json=GOOD, headers=viewer_headers)).status_code == 403
    bad = [
        {**GOOD, "gas_threshold": 50},
        {**GOOD, "gas_hysteresis": 1200},  # must be below the threshold
        {**GOOD, "auto_light": "yes"},
        {**GOOD, "telemetry_interval_ms": 100},
        {**GOOD, "version": 99},  # server assigns versions
        {k: v for k, v in GOOD.items() if k != "auto_light"},  # full object required
    ]
    for body in bad:
        assert (await client.put(URL, json=body, headers=admin_headers)).status_code == 422, body
    assert publisher.retained == {}


async def test_broker_down_saves_nothing(app, client, admin_headers, publisher):
    await create_device(app)
    publisher.connected = False
    assert (await client.put(URL, json=GOOD, headers=admin_headers)).status_code == 503
    publisher.connected = True
    assert (await client.get(URL, headers=admin_headers)).json()["is_default"] is True
