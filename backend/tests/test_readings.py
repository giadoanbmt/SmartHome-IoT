from datetime import UTC, datetime, timedelta

from app.models import DeviceEvent, Reading
from tests.conftest import create_device

BASE = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)


async def seed(app):
    await create_device(app)
    async with app.state.db.sessionmaker() as s, s.begin():
        for i, (temp, gas) in enumerate([(20, 100), (22, 300), (30, 2000)]):
            # two readings in the 10:00 minute, one in 10:01
            ts = BASE + timedelta(seconds=[10, 40, 70][i])
            s.add(
                Reading(
                    device_id="esp32-01", ts=ts, temp_c=temp, gas_raw=gas, light_pct=50, distance_cm=100 - i
                )
            )
        for i, t in enumerate(["boot", "gas_alarm", "gas_clear"]):
            s.add(DeviceEvent(device_id="esp32-01", ts=BASE + timedelta(seconds=i), type=t))


def q(**params) -> dict[str, str]:
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in params.items()}


async def test_bucketed_readings(app, client, viewer_headers):
    await seed(app)
    r = await client.get(
        "/api/devices/esp32-01/readings",
        params=q(**{"from": BASE, "to": BASE + timedelta(minutes=5), "bucket": "1m"}),
        headers=viewer_headers,
    )
    assert r.status_code == 200, r.text
    pts = r.json()["points"]
    assert len(pts) == 2
    assert pts[0]["temp_c"] == 21.0 and pts[0]["gas_raw"] == 200 and pts[0]["gas_max"] == 300
    assert pts[0]["distance_cm"] == 99  # min distance in bucket
    assert pts[1]["gas_max"] == 2000


async def test_raw_readings_and_limits(app, client, viewer_headers):
    await seed(app)
    url = "/api/devices/esp32-01/readings"
    r = await client.get(
        url,
        params=q(**{"from": BASE, "to": BASE + timedelta(hours=1), "bucket": "raw"}),
        headers=viewer_headers,
    )
    assert [p["temp_c"] for p in r.json()["points"]] == [20, 22, 30]

    too_big_raw = q(**{"from": BASE, "to": BASE + timedelta(hours=7), "bucket": "raw"})
    assert (await client.get(url, params=too_big_raw, headers=viewer_headers)).status_code == 422
    too_many = q(**{"from": BASE, "to": BASE + timedelta(days=30), "bucket": "1m"})
    assert (await client.get(url, params=too_many, headers=viewer_headers)).status_code == 422
    reversed_range = q(**{"from": BASE, "to": BASE - timedelta(minutes=1)})
    assert (await client.get(url, params=reversed_range, headers=viewer_headers)).status_code == 422
    assert (await client.get("/api/devices/nope/readings", headers=viewer_headers)).status_code == 404


async def test_events_newest_first_with_filter(app, client, viewer_headers):
    await seed(app)
    r = await client.get("/api/devices/esp32-01/events", headers=viewer_headers)
    assert [e["type"] for e in r.json()] == ["gas_clear", "gas_alarm", "boot"]
    r = await client.get("/api/devices/esp32-01/events", params={"type": "gas_alarm"}, headers=viewer_headers)
    assert [e["type"] for e in r.json()] == ["gas_alarm"]


async def test_device_list_shape(app, client, viewer_headers):
    await create_device(app)
    r = await client.get("/api/devices", headers=viewer_headers)
    assert r.json()[0].keys() >= {"id", "online", "state", "telemetry", "last_seen_at"}
