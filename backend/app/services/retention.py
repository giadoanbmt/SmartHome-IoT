"""Data retention: roll raw readings up into hourly rows, then expire old data in small batches.

Order inside `run_once` matters: hourly aggregates are written BEFORE any raw reading is deleted, and raw
rows are only deleted up to the point the aggregation has actually covered (a bounded catch-up run never
loses data). Raw deletion is aligned to whole hours so an hour is never aggregated from partial data.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, literal_column, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Alert, Command, DeviceEvent, Reading, ReadingHourly

log = logging.getLogger(__name__)

HOUR = timedelta(hours=1)
BUCKET_ORIGIN = datetime(2024, 1, 1, tzinfo=UTC)  # same origin as the history API
MAX_HOURS_PER_RUN = 24 * 45  # per device; a longer backlog is finished by the next runs
BATCH = 5000
METRICS = ("temp_c", "humidity", "gas_raw", "light_pct", "distance_cm")


def floor_hour(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


@dataclass
class RetentionResult:
    hours_aggregated: int = 0
    readings_deleted: int = 0
    hourly_deleted: int = 0
    commands_deleted: int = 0
    events_deleted: int = 0
    alerts_deleted: int = 0
    aggregated_through: datetime | None = field(default=None)


class RetentionService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        readings_days: int = 30,
        hourly_days: int = 365,
        events_days: int = 90,
    ) -> None:
        self._sm = sessionmaker
        self.readings_days = readings_days
        self.hourly_days = hourly_days
        self.events_days = events_days

    async def run_once(self, now: datetime) -> RetentionResult:
        now = now.astimezone(UTC)
        res = RetentionResult()
        through = await self._aggregate(now, res)
        res.aggregated_through = through

        # never delete raw rows the roll-up has not covered yet
        raw_cutoff = min(floor_hour(now - timedelta(days=self.readings_days)), through)
        res.readings_deleted = await self._delete_batches(Reading, Reading.ts < raw_cutoff)
        res.hourly_deleted = await self._delete_batches(
            ReadingHourly, ReadingHourly.bucket_start < now - timedelta(days=self.hourly_days)
        )
        ev_cutoff = now - timedelta(days=self.events_days)
        res.commands_deleted = await self._delete_batches(Command, Command.created_at < ev_cutoff)
        res.events_deleted = await self._delete_batches(DeviceEvent, DeviceEvent.ts < ev_cutoff)
        res.alerts_deleted = await self._delete_batches(
            Alert, Alert.status == "resolved", Alert.resolved_at < ev_cutoff
        )
        log.info("retention: %s", res)
        return res

    async def _aggregate(self, now: datetime, res: RetentionResult) -> datetime:
        """Aggregate every complete hour not yet rolled up. Returns the instant up to which all devices
        are covered (the end of the last complete hour when nothing is behind)."""
        last_complete = floor_hour(now)  # exclusive end: the current hour is still filling
        through = last_complete
        async with self._sm() as s:
            firsts = (
                await s.execute(select(Reading.device_id, func.min(Reading.ts)).group_by(Reading.device_id))
            ).all()
            marks = dict(
                (
                    await s.execute(
                        select(ReadingHourly.device_id, func.max(ReadingHourly.bucket_start)).group_by(
                            ReadingHourly.device_id
                        )
                    )
                ).all()
            )
        for device_id, first_ts in firsts:
            start = floor_hour(first_ts)
            mark = marks.get(device_id)
            if mark is not None:
                # re-do the last aggregated hour as well (late rows); older hours are final
                start = max(start, floor_hour(mark) - HOUR)
            # Skip ahead to the first raw row at/after `start`: after a long gap (device offline > a run's
            # window) an empty window would otherwise never advance and block raw deletion forever.
            async with self._sm() as s:
                next_ts = await s.scalar(
                    select(func.min(Reading.ts)).where(Reading.device_id == device_id, Reading.ts >= start)
                )
            if next_ts is None:
                continue  # nothing left to aggregate for this device
            start = max(start, floor_hour(next_ts))
            end = min(last_complete, start + MAX_HOURS_PER_RUN * HOUR)
            if start >= end:
                continue
            async with self._sm() as s, s.begin():
                res.hours_aggregated += await self._upsert_hours(s, device_id, start, end)
            through = min(through, end)
        return through

    @staticmethod
    async def _upsert_hours(s: AsyncSession, device_id: str, start: datetime, end: datetime) -> int:
        b = func.date_bin(HOUR, Reading.ts, BUCKET_ORIGIN).label("b")
        cols: list = [Reading.device_id, b, func.count().label("samples")]
        names = ["device_id", "bucket_start", "samples"]
        for m in METRICS:
            col = getattr(Reading, m)
            cols += [func.avg(col), func.min(col), func.max(col)]
            names += [f"{m}_avg", f"{m}_min", f"{m}_max"]
        sel = (
            select(*cols)
            .where(Reading.device_id == device_id, Reading.ts >= start, Reading.ts < end)
            .group_by(Reading.device_id, literal_column("b"))
        )
        ins = pg_insert(ReadingHourly).from_select(names, sel)
        ins = ins.on_conflict_do_update(
            index_elements=["device_id", "bucket_start"],
            set_={n: ins.excluded[n] for n in names[2:]},
        )
        result = await s.execute(ins)
        return result.rowcount or 0

    async def _delete_batches(self, model, *where) -> int:
        """DELETE ... LIMIT-style in separate short transactions to avoid long locks."""
        pk = list(model.__table__.primary_key.columns)
        total = 0
        while True:
            async with self._sm() as s, s.begin():
                picked = select(*pk).where(*where).limit(BATCH)
                if len(pk) == 1:
                    stmt = delete(model).where(pk[0].in_(picked))
                else:
                    stmt = delete(model).where(tuple_(*pk).in_(picked))
                n = (await s.execute(stmt)).rowcount or 0
            total += n
            if n < BATCH:
                return total
