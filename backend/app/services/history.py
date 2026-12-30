"""Bucketed history queries, stitched across raw readings and the hourly roll-up.

Policy by bucket size:
- 1h / 1d: the part of the range older than the raw retention window comes from `readings_hourly`, the
  rest from raw readings. The boundary is the first bucket edge at or after (now - raw retention), so every
  bucket is computed from exactly one source (no overlap, no duplicates).
- raw / 1m / 5m / 15m: raw readings only. Beyond raw retention nothing exists, so such ranges simply
  return no points there (no error, no clamping).
Gaps: only buckets that have data are returned, as before.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Reading, ReadingHourly
from app.schemas import ReadingPoint

BUCKETS = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "1d": timedelta(days=1),
}
BUCKET_ORIGIN = datetime(2024, 1, 1, tzinfo=UTC)


def _r(v: Any, nd: int = 1) -> float | None:
    return None if v is None else round(float(v), nd)


def ceil_to_step(dt: datetime, step: timedelta) -> datetime:
    n = -((BUCKET_ORIGIN - dt) // step)  # ceil((dt - origin) / step)
    return BUCKET_ORIGIN + n * step


async def _raw_points(
    s: AsyncSession, device_id: str, step: timedelta, start: datetime, end: datetime
) -> list[ReadingPoint]:
    b = func.date_bin(step, Reading.ts, BUCKET_ORIGIN).label("b")
    stmt = (
        select(
            b,
            func.avg(Reading.temp_c),
            func.avg(Reading.humidity),
            func.avg(Reading.gas_raw),
            func.max(Reading.gas_raw),
            func.avg(Reading.light_pct),
            func.min(Reading.distance_cm),
        )
        .where(Reading.device_id == device_id, Reading.ts >= start, Reading.ts < end)
        # group/order by the alias: repeating date_bin() with fresh bind params is not "the same expression"
        .group_by(literal_column("b"))
        .order_by(literal_column("b"))
    )
    return [
        ReadingPoint(
            ts=row[0],
            temp_c=_r(row[1]),
            humidity=_r(row[2]),
            gas_raw=_r(row[3], 0),
            gas_max=_r(row[4], 0),
            light_pct=_r(row[5], 0),
            distance_cm=_r(row[6]),
        )
        for row in await s.execute(stmt)
    ]


def _wavg(col: Any) -> Any:
    """Sample-weighted average of hourly averages (hours with a NULL metric are excluded from the weight)."""
    return func.sum(col * ReadingHourly.samples) / func.nullif(
        func.sum(case((col.is_not(None), ReadingHourly.samples), else_=0)), 0
    )


async def _hourly_points(
    s: AsyncSession, device_id: str, step: timedelta, start: datetime, end: datetime
) -> list[ReadingPoint]:
    H = ReadingHourly
    b = func.date_bin(step, H.bucket_start, BUCKET_ORIGIN).label("b")
    stmt = (
        select(
            b,
            _wavg(H.temp_c_avg),
            _wavg(H.humidity_avg),
            _wavg(H.gas_raw_avg),
            func.max(H.gas_raw_max),
            _wavg(H.light_pct_avg),
            func.min(H.distance_cm_min),
        )
        .where(H.device_id == device_id, H.bucket_start >= start, H.bucket_start < end)
        .group_by(literal_column("b"))
        .order_by(literal_column("b"))
    )
    return [
        ReadingPoint(
            ts=row[0],
            temp_c=_r(row[1]),
            humidity=_r(row[2]),
            gas_raw=_r(row[3], 0),
            gas_max=_r(row[4], 0),
            light_pct=_r(row[5], 0),
            distance_cm=_r(row[6]),
        )
        for row in await s.execute(stmt)
    ]


async def bucketed_points(
    s: AsyncSession,
    device_id: str,
    bucket: str,
    start: datetime,
    end: datetime,
    raw_retention: timedelta,
    now: datetime | None = None,
) -> list[ReadingPoint]:
    step = BUCKETS[bucket]
    if step < timedelta(hours=1):
        return await _raw_points(s, device_id, step, start, end)
    now = now or datetime.now(UTC)
    boundary = ceil_to_step(now - raw_retention, step)
    points: list[ReadingPoint] = []
    if start < boundary:
        points += await _hourly_points(s, device_id, step, start, min(end, boundary))
    if end > boundary:
        points += await _raw_points(s, device_id, step, max(start, boundary), end)
    return points
