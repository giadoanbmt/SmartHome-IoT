"""Alert engine: turns device data into alerts (open -> acknowledged -> resolved) and notifications.

Sources per kind:
- gas_leak, presence: the device's own state/events (the gas threshold lives on the ESP32).
- high_temp, high_humidity: telemetry vs. rule threshold, with hysteresis and a minimum duration.
- device_offline: broker LWT `offline`, or no data for `threshold` seconds (watchdog).
- sensor_error: `sensor_error` event; resolved when the sensor reports values again.

At most one open alert per (device, kind) is guaranteed by a partial unique index.
"""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Alert, AlertRule, Device, User
from app.services.hub import Hub
from app.services.notifier import Notifier

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rule:
    kind: str
    enabled: bool
    severity: str
    threshold: float | None
    hysteresis: float
    duration_s: int
    notify: bool


DEFAULT_RULES: dict[str, Rule] = {
    r.kind: r
    for r in (
        Rule("gas_leak", True, "critical", None, 0, 0, True),
        Rule("high_temp", True, "warning", 35, 2, 60, True),
        Rule("high_humidity", True, "info", 85, 5, 300, False),
        Rule("device_offline", True, "warning", 30, 0, 0, True),  # threshold = seconds without data
        Rule("presence", True, "info", None, 0, 0, True),
        Rule("sensor_error", True, "warning", None, 0, 0, False),
    )
}
THRESHOLD_KINDS = {"high_temp", "high_humidity", "device_offline"}

SEVERITY_LABEL = {"critical": "NGHIÊM TRỌNG", "warning": "CẢNH BÁO", "info": "THÔNG BÁO"}
SEVERITY_ICON = {"critical": "🚨", "warning": "⚠️", "info": "ℹ️"}  # noqa: RUF001
RESOLVED_TEXT = {
    "gas_leak": "Nồng độ gas đã trở lại bình thường",
    "high_temp": "Nhiệt độ đã trở lại bình thường",
    "high_humidity": "Độ ẩm đã trở lại bình thường",
    "device_offline": "Thiết bị đã kết nối lại",
    "presence": "Người đã rời đi",
    "sensor_error": "Cảm biến đã hoạt động lại",
}


def alert_dict(a: Alert, acknowledged_by: str | None = None) -> dict[str, Any]:
    return {
        "id": a.id,
        "device_id": a.device_id,
        "kind": a.kind,
        "severity": a.severity,
        "status": a.status,
        "message": a.message,
        "value": a.value,
        "started_at": a.started_at.isoformat(),
        "updated_at": a.updated_at.isoformat(),
        "acknowledged_at": a.acknowledged_at.isoformat() if a.acknowledged_at else None,
        "acknowledged_by": acknowledged_by,
        "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
        "notified": a.notified,
    }


class AlertEngine:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        hub: Hub,
        notifier: Notifier,
        cooldown_s: int,
        timezone: str,
    ):
        self._sm = sessionmaker
        self._hub = hub
        self._notifier = notifier
        self._cooldown = timedelta(seconds=cooldown_s)
        self._tz = ZoneInfo(timezone)
        self.rules: dict[str, Rule] = dict(DEFAULT_RULES)
        self._exceed_since: dict[tuple[str, str], datetime] = {}

    # ---------- rules ----------

    async def load_rules(self) -> None:
        rules = dict(DEFAULT_RULES)
        async with self._sm() as s:
            for r in await s.scalars(select(AlertRule)):
                if r.kind in rules:
                    rules[r.kind] = Rule(
                        r.kind, r.enabled, r.severity, r.threshold, r.hysteresis, r.duration_s, r.notify
                    )
        self.rules = rules
        self._exceed_since.clear()

    # ---------- observers (called by the ingestor after its own commit) ----------

    async def on_telemetry(self, device_id: str, t: dict[str, Any], now: datetime) -> None:
        await self.resolve(device_id, "device_offline", now)
        await self._threshold(
            device_id, "high_temp", t.get("temp_c"), now, "Nhiệt độ cao: {v:.1f}°C (ngưỡng {th:g}°C)"
        )
        await self._threshold(
            device_id, "high_humidity", t.get("humidity"), now, "Độ ẩm cao: {v:.0f}% (ngưỡng {th:g}%)"
        )
        if t.get("temp_c") is not None:
            await self.resolve(device_id, "sensor_error", now)

    async def on_state(self, device_id: str, state: dict[str, Any], now: datetime) -> None:
        if state.get("gas_alarm"):
            await self.open(device_id, "gas_leak", now, "Phát hiện rò rỉ khí gas")
        else:
            await self.resolve(device_id, "gas_leak", now)
        if state.get("presence"):
            await self.open(device_id, "presence", now, "Phát hiện có người")
        else:
            await self.resolve(device_id, "presence", now)

    async def on_event(
        self, device_id: str, type_: str, value: float | None, detail: str | None, now: datetime
    ) -> None:
        if type_ == "gas_alarm":
            await self.open(
                device_id, "gas_leak", now, f"Phát hiện rò rỉ khí gas (giá trị {value or 0:.0f})", value
            )
        elif type_ == "gas_clear":
            await self.resolve(device_id, "gas_leak", now)
        elif type_ == "presence_detected":
            await self.open(
                device_id, "presence", now, f"Phát hiện có người (cách {value or 0:.0f} cm)", value
            )
        elif type_ == "presence_cleared":
            await self.resolve(device_id, "presence", now)
        elif type_ == "sensor_error":
            await self.open(device_id, "sensor_error", now, f"Lỗi cảm biến {detail or ''}".strip())

    async def on_status(self, device_id: str, online: bool, now: datetime) -> None:
        if online:
            await self.resolve(device_id, "device_offline", now)
        else:
            await self.open(device_id, "device_offline", now, "Thiết bị mất kết nối với broker")

    async def check_silence(self, now: datetime) -> None:
        """Watchdog: devices that look online but have sent nothing for `threshold` seconds."""
        rule = self.rules["device_offline"]
        if not rule.enabled or rule.threshold is None:
            return
        limit = now - timedelta(seconds=rule.threshold)
        async with self._sm() as s:
            silent = list(
                await s.scalars(select(Device.id).where(Device.online.is_(True), Device.last_seen_at < limit))
            )
        for device_id in silent:
            await self.open(
                device_id,
                "device_offline",
                now,
                f"Không nhận được dữ liệu từ thiết bị trong {rule.threshold:g} giây",
            )

    # ---------- user actions ----------

    async def acknowledge(self, alert_id: int, user: User, now: datetime) -> Alert | None:
        """Returns the alert (unchanged if already acknowledged/resolved), or None if it does not exist."""
        async with self._sm() as s, s.begin():
            alert = await s.get(Alert, alert_id, with_for_update=True)
            if alert is None or alert.status != "active":
                return alert
            alert.status = "acknowledged"
            alert.acknowledged_at = now
            alert.acknowledged_by = user.id
            alert.updated_at = now
        self._publish(alert, user.username)
        return alert

    # ---------- core ----------

    async def _threshold(
        self, device_id: str, kind: str, value: float | None, now: datetime, fmt: str
    ) -> None:
        rule = self.rules[kind]
        if not rule.enabled or rule.threshold is None or value is None:
            return
        key = (device_id, kind)
        if value > rule.threshold:
            since = self._exceed_since.setdefault(key, now)
            if (now - since).total_seconds() >= rule.duration_s:
                await self.open(device_id, kind, now, fmt.format(v=value, th=rule.threshold), value)
            return
        self._exceed_since.pop(key, None)  # dipped below: the duration timer restarts
        if value < rule.threshold - rule.hysteresis:
            await self.resolve(device_id, kind, now)

    async def open(
        self, device_id: str, kind: str, now: datetime, message: str, value: float | None = None
    ) -> None:
        rule = self.rules[kind]
        if not rule.enabled:
            return
        try:
            async with self._sm() as s, s.begin():
                existing = await s.scalar(
                    select(Alert.id).where(
                        Alert.device_id == device_id, Alert.kind == kind, Alert.status != "resolved"
                    )
                )
                if existing is not None:
                    return
                last_resolved = await s.scalar(
                    select(func.max(Alert.resolved_at)).where(
                        Alert.device_id == device_id, Alert.kind == kind
                    )
                )
                notify = rule.notify and (last_resolved is None or now - last_resolved >= self._cooldown)
                alert = Alert(
                    device_id=device_id,
                    kind=kind,
                    severity=rule.severity,
                    status="active",
                    message=message[:255],
                    value=value,
                    started_at=now,
                    updated_at=now,
                    notified=notify,
                )
                s.add(alert)
                device_name = (await s.get(Device, device_id)).name  # type: ignore[union-attr]
        except IntegrityError:
            return  # a concurrent writer (ingest vs. watchdog) opened it first
        log.info("alert opened: %s %s", device_id, kind)
        self._publish(alert)
        if notify:
            self._notifier.send(self._text(rule.severity, device_name, message, now))

    async def resolve(self, device_id: str, kind: str, now: datetime) -> None:
        async with self._sm() as s, s.begin():
            alerts = list(
                await s.scalars(
                    update(Alert)
                    .where(Alert.device_id == device_id, Alert.kind == kind, Alert.status != "resolved")
                    .values(status="resolved", resolved_at=now, updated_at=now)
                    .returning(Alert)
                )
            )
            device = await s.get(Device, device_id) if alerts else None
            ack_ids = {a.acknowledged_by for a in alerts if a.acknowledged_by}
            names = (
                dict(
                    (await s.execute(select(User.id, User.username).where(User.id.in_(ack_ids))))
                    .tuples()
                    .all()
                )
                if ack_ids
                else {}
            )
        for alert in alerts:
            log.info("alert resolved: %s %s", device_id, kind)
            self._publish(alert, names.get(alert.acknowledged_by) if alert.acknowledged_by else None)
            if alert.notified and alert.severity != "info" and device is not None:
                self._notifier.send(f"✅ {device.name}: {RESOLVED_TEXT[kind]} ({self._local(now)})")

    def _publish(self, alert: Alert, acknowledged_by: str | None = None) -> None:
        self._hub.publish(
            {"type": "alert", "device_id": alert.device_id, "data": alert_dict(alert, acknowledged_by)}
        )

    def _local(self, dt: datetime) -> str:
        return dt.astimezone(self._tz).strftime("%H:%M:%S %d/%m/%Y")

    def _text(self, severity: str, device_name: str, message: str, now: datetime) -> str:
        head = f"{SEVERITY_ICON[severity]} [{SEVERITY_LABEL[severity]}]"
        return f"{head} {device_name}: {message}\n{self._local(now)}"

    def with_rule(self, rule: Rule) -> None:
        self.rules = {**self.rules, rule.kind: rule}
        self._exceed_since = {k: v for k, v in self._exceed_since.items() if k[1] != rule.kind}


def merge_rule(current: Rule, changes: dict[str, Any]) -> Rule:
    return replace(current, **changes)


def utcnow() -> datetime:
    return datetime.now(UTC)
