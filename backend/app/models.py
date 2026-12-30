import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

TZ = DateTime(timezone=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('admin', 'viewer')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    online: Mapped[bool] = mapped_column(Boolean, default=False)
    # Announced in the device's `state`; NULL = unknown (old firmware, treated as the full home set).
    variant: Mapped[str | None] = mapped_column(String(32))
    capabilities: Mapped[list[str] | None] = mapped_column(JSONB)
    last_seen_at: Mapped[datetime | None] = mapped_column(TZ)
    last_state: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    state_updated_at: Mapped[datetime | None] = mapped_column(TZ)
    last_telemetry: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    telemetry_updated_at: Mapped[datetime | None] = mapped_column(TZ)
    # Last config published on the retained `config` topic (includes `version`); NULL = never sent.
    config: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    config_updated_at: Mapped[datetime | None] = mapped_column(TZ)
    config_updated_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Reading(Base):
    """One row per telemetry message (fixed sensor set, so a wide row beats key/value)."""

    __tablename__ = "readings"
    __table_args__ = (Index("ix_readings_device_ts", "device_id", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    ts: Mapped[datetime] = mapped_column(TZ)
    temp_c: Mapped[float | None] = mapped_column(Float)
    humidity: Mapped[float | None] = mapped_column(Float)
    gas_raw: Mapped[int | None] = mapped_column(Integer)
    light_raw: Mapped[int | None] = mapped_column(Integer)
    light_pct: Mapped[int | None] = mapped_column(Integer)
    distance_cm: Mapped[float | None] = mapped_column(Float)
    rssi: Mapped[int | None] = mapped_column(Integer)


class ReadingHourly(Base):
    """Hourly roll-up of `readings`, kept after raw rows expire. Hours are `date_bin` buckets (UTC origin).

    `samples` is the number of raw rows in the hour. Metrics: temp_c, humidity, gas_raw, light_pct,
    distance_cm (light_raw and rssi are not rolled up).
    """

    __tablename__ = "readings_hourly"

    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    bucket_start: Mapped[datetime] = mapped_column(TZ, primary_key=True)
    samples: Mapped[int] = mapped_column(Integer)
    temp_c_avg: Mapped[float | None] = mapped_column(Float)
    temp_c_min: Mapped[float | None] = mapped_column(Float)
    temp_c_max: Mapped[float | None] = mapped_column(Float)
    humidity_avg: Mapped[float | None] = mapped_column(Float)
    humidity_min: Mapped[float | None] = mapped_column(Float)
    humidity_max: Mapped[float | None] = mapped_column(Float)
    gas_raw_avg: Mapped[float | None] = mapped_column(Float)
    gas_raw_min: Mapped[float | None] = mapped_column(Float)
    gas_raw_max: Mapped[float | None] = mapped_column(Float)
    light_pct_avg: Mapped[float | None] = mapped_column(Float)
    light_pct_min: Mapped[float | None] = mapped_column(Float)
    light_pct_max: Mapped[float | None] = mapped_column(Float)
    distance_cm_avg: Mapped[float | None] = mapped_column(Float)
    distance_cm_min: Mapped[float | None] = mapped_column(Float)
    distance_cm_max: Mapped[float | None] = mapped_column(Float)


class DeviceEvent(Base):
    __tablename__ = "device_events"
    __table_args__ = (Index("ix_device_events_device_ts", "device_id", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    ts: Mapped[datetime] = mapped_column(TZ)
    type: Mapped[str] = mapped_column(String(32))
    value: Mapped[float | None] = mapped_column(Float)
    detail: Mapped[str | None] = mapped_column(String(255))
    received_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Command(Base):
    __tablename__ = "commands"
    __table_args__ = (
        Index("ix_commands_device_created", "device_id", "created_at"),
        CheckConstraint("status IN ('pending', 'ok', 'failed', 'timeout')", name="ck_commands_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    actuator: Mapped[str] = mapped_column(String(16))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error: Mapped[str | None] = mapped_column(String(64))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    acked_at: Mapped[datetime | None] = mapped_column(TZ)


class AlertRule(Base):
    """Per-kind alert settings. `threshold` meaning depends on the kind (degC, %, or seconds of silence)."""

    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint("severity IN ('critical', 'warning', 'info')", name="ck_alert_rules_severity"),
    )

    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    severity: Mapped[str] = mapped_column(String(16))
    threshold: Mapped[float | None] = mapped_column(Float)
    hysteresis: Mapped[float] = mapped_column(Float, default=0)
    duration_s: Mapped[int] = mapped_column(Integer, default=0)
    notify: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), onupdate=func.now())


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'acknowledged', 'resolved')", name="ck_alerts_status"),
        CheckConstraint("severity IN ('critical', 'warning', 'info')", name="ck_alerts_severity"),
        Index("ix_alerts_started", "started_at"),
        # At most one open (not resolved) alert per device and kind.
        Index(
            "uq_alerts_open_per_kind",
            "device_id",
            "kind",
            unique=True,
            postgresql_where=text("status <> 'resolved'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="active")
    message: Mapped[str] = mapped_column(String(255))
    value: Mapped[float | None] = mapped_column(Float)
    started_at: Mapped[datetime] = mapped_column(TZ)
    updated_at: Mapped[datetime] = mapped_column(TZ)
    acknowledged_at: Mapped[datetime | None] = mapped_column(TZ)
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(TZ)
    notified: Mapped[bool] = mapped_column(Boolean, default=False)
