from datetime import UTC, datetime, timedelta

from app.models import Reading, ReadingHourly
from app.services.history import ceil_to_step
from tests.conftest import create_device


async def test_ceil_to_step():
    assert ceil_to_step(datetime(2026, 5, 31, 12, 30, tzinfo=UTC), timedelta(days=1)) == datetime(
        2026, 6, 1, tzinfo=UTC
    )
    d = datetime(2026, 6, 1, tzinfo=UTC)
    assert ceil_to_step(d, timedelta(days=1)) == d


async def test_stitched_1d_and_1h(app, client, viewer_headers):
    await create_device(app)
    now = datetime.now(UTC)
    boundary = ceil_to_step(now - timedelta(days=30), timedelta(days=1))
    old_day = boundary - timedelta(days=2)  # only hourly exists
    async with app.state.db.sessionmaker() as s, s.begin():
        # old day: two hourly rows, weights 1 and 3 -> weighted avg temp 25
        s.add(
            ReadingHourly(
                device_id="esp32-01",
                bucket_start=old_day + timedelta(hours=1),
                samples=1,
                temp_c_avg=10,
                gas_raw_avg=100,
                gas_raw_max=150,
                distance_cm_min=40,
            )
        )
        s.add(
            ReadingHourly(
                device_id="esp32-01",
                bucket_start=old_day + timedelta(hours=2),
                samples=3,
                temp_c_avg=30,
                gas_raw_avg=200,
                gas_raw_max=900,
                distance_cm_min=70,
            )
        )
        # hourly row that overlaps the raw window must NOT be used (raw wins) -> no duplicate bucket
        s.add(
            ReadingHourly(
                device_id="esp32-01", bucket_start=boundary + timedelta(hours=1), samples=1, temp_c_avg=-5
            )
        )
        s.add(Reading(device_id="esp32-01", ts=boundary + timedelta(hours=1, minutes=5), temp_c=21))
    url = "/api/devices/esp32-01/readings"
    r = await client.get(
        url,
        params={
            "from": (old_day - timedelta(hours=1)).isoformat(),
            "to": (boundary + timedelta(days=1)).isoformat(),
            "bucket": "1d",
        },
        headers=viewer_headers,
    )
    assert r.status_code == 200, r.text
    pts = r.json()["points"]
    assert len(pts) == 2
    assert pts[0]["temp_c"] == 25 and pts[0]["gas_max"] == 900 and pts[0]["distance_cm"] == 40
    assert pts[0]["gas_raw"] == 175  # (100*1 + 200*3) / 4
    assert pts[1]["temp_c"] == 21  # from raw, not the overlapping hourly row

    r = await client.get(
        url,
        params={
            "from": (old_day).isoformat(),
            "to": (boundary + timedelta(days=1)).isoformat(),
            "bucket": "1h",
        },
        headers=viewer_headers,
    )
    temps = [p["temp_c"] for p in r.json()["points"]]
    assert temps == [10, 30, 21]


async def test_small_bucket_beyond_raw_retention_is_empty(app, client, viewer_headers):
    await create_device(app)
    end = datetime.now(UTC) - timedelta(days=60)
    r = await client.get(
        "/api/devices/esp32-01/readings",
        params={"from": (end - timedelta(hours=2)).isoformat(), "to": end.isoformat(), "bucket": "5m"},
        headers=viewer_headers,
    )
    assert r.status_code == 200 and r.json()["points"] == []
