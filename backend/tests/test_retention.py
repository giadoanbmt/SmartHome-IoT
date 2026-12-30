from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.models import Alert, Command, DeviceEvent, Reading, ReadingHourly
from app.services.retention import RetentionService
from tests.conftest import create_device

NOW = datetime(2026, 6, 30, 12, 30, tzinfo=UTC)


def svc(app) -> RetentionService:
    return RetentionService(app.state.db.sessionmaker, 30, 365, 90)


async def count(app, model) -> int:
    async with app.state.db.sessionmaker() as s:
        return await s.scalar(select(func.count()).select_from(model))


def reading(ts: datetime, temp: float | None, gas: int = 100, dist: float = 50) -> Reading:
    return Reading(
        device_id="esp32-01", ts=ts, temp_c=temp, humidity=50, gas_raw=gas, light_pct=40, distance_cm=dist
    )


async def test_aggregates_and_is_idempotent(app):
    await create_device(app)
    h = datetime(2026, 6, 30, 9, 0, tzinfo=UTC)
    async with app.state.db.sessionmaker() as s, s.begin():
        s.add_all(
            [
                reading(h + timedelta(minutes=5), 20, gas=100, dist=80),
                reading(h + timedelta(minutes=35), 30, gas=500, dist=20),
                reading(h + timedelta(minutes=40), None, gas=300, dist=60),
                reading(NOW - timedelta(minutes=10), 99),  # current hour: not complete, not aggregated
            ]
        )
    await svc(app).run_once(NOW)
    await svc(app).run_once(NOW)
    async with app.state.db.sessionmaker() as s:
        rows = list(await s.scalars(select(ReadingHourly)))
    assert len(rows) == 1
    r = rows[0]
    assert r.bucket_start == h and r.samples == 3
    assert (r.temp_c_avg, r.temp_c_min, r.temp_c_max) == (25, 20, 30)
    assert (r.gas_raw_avg, r.gas_raw_max, r.distance_cm_min) == (300, 500, 20)


async def test_aggregates_before_raw_delete_and_boundary(app):
    await create_device(app)
    cutoff = NOW - timedelta(days=30)  # 2026-05-31 12:30
    old_hour = datetime(2026, 5, 31, 11, 0, tzinfo=UTC)  # entirely before cutoff hour (12:00)
    keep = datetime(2026, 5, 31, 12, 10, tzinfo=UTC)  # same hour as cutoff: hour not complete -> kept
    async with app.state.db.sessionmaker() as s, s.begin():
        s.add_all([reading(old_hour + timedelta(minutes=1), 10), reading(keep, 11)])
    res = await svc(app).run_once(NOW)
    assert res.readings_deleted == 1 and cutoff > keep
    async with app.state.db.sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Reading)) == 1
        h = await s.get(ReadingHourly, ("esp32-01", old_hour))
        assert h is not None and h.temp_c_avg == 10


async def test_hourly_and_events_expiry_and_open_alerts_kept(app):
    await create_device(app)
    old = NOW - timedelta(days=100)

    def alert(status: str) -> Alert:
        return Alert(
            device_id="esp32-01",
            kind=f"k{status}",
            severity="info",
            status=status,
            message="m",
            started_at=old,
            updated_at=old,
            resolved_at=old if status == "resolved" else None,
        )

    async with app.state.db.sessionmaker() as s, s.begin():
        s.add_all([alert("resolved"), alert("active"), alert("acknowledged")])
        s.add(DeviceEvent(device_id="esp32-01", ts=old, type="boot"))
        s.add(DeviceEvent(device_id="esp32-01", ts=NOW - timedelta(days=1), type="boot"))
        s.add(ReadingHourly(device_id="esp32-01", bucket_start=NOW - timedelta(days=400), samples=1))
        s.add(ReadingHourly(device_id="esp32-01", bucket_start=NOW - timedelta(days=100), samples=1))
        s.add(
            Command(
                id=__import__("uuid").uuid4(),
                device_id="esp32-01",
                actuator="fan",
                payload={},
                created_at=old,
            )
        )
    res = await svc(app).run_once(NOW)
    assert (res.alerts_deleted, res.events_deleted, res.hourly_deleted, res.commands_deleted) == (1, 1, 1, 1)
    async with app.state.db.sessionmaker() as s:
        kinds = set(await s.scalars(select(Alert.status)))
    assert kinds == {"active", "acknowledged"}
    assert await count(app, ReadingHourly) == 1


async def test_long_gap_does_not_stall_aggregation(app):
    """Aggregated mark ~70 days back, next raw row 10 days back: the first window (mark-1h + 45 days) is
    empty. It used to stay empty forever (mark never advanced); now the run skips ahead to the next row."""
    await create_device(app)
    mark = datetime(2026, 4, 21, 8, 0, tzinfo=UTC)  # ~70 days before NOW
    recent = datetime(2026, 6, 20, 8, 0, tzinfo=UTC)  # 10 days before NOW
    async with app.state.db.sessionmaker() as s, s.begin():
        s.add(ReadingHourly(device_id="esp32-01", bucket_start=mark, samples=1))
        s.add_all([reading(mark - timedelta(hours=2), 10), reading(recent + timedelta(minutes=5), 20)])
    res = await svc(app).run_once(NOW)
    async with app.state.db.sessionmaker() as s:
        hours = {r.bucket_start for r in await s.scalars(select(ReadingHourly))}
    assert recent in hours
    assert res.aggregated_through == datetime(2026, 6, 30, 12, 0, tzinfo=UTC)
    assert await count(app, Reading) == 1  # old row purged (older than 30 days), recent one kept
