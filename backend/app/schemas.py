import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.mqtt.contract import FULL_HOME_CAPABILITIES


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: Literal["admin", "viewer"]


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user: UserOut


def _effective_capabilities(v: Any) -> Any:
    return list(FULL_HOME_CAPABILITIES) if v is None else v


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    online: bool
    variant: str | None = None
    capabilities: Annotated[list[str], BeforeValidator(_effective_capabilities)]  # full home set if unknown
    last_seen_at: datetime | None
    state: dict[str, Any] | None = Field(validation_alias="last_state")
    state_updated_at: datetime | None
    telemetry: dict[str, Any] | None = Field(validation_alias="last_telemetry")
    telemetry_updated_at: datetime | None


class ReadingPoint(BaseModel):
    ts: datetime
    temp_c: float | None = None
    humidity: float | None = None
    gas_raw: float | None = None
    gas_max: float | None = None  # bucketed only: peak gas in the bucket
    light_pct: float | None = None
    distance_cm: float | None = None


class ReadingsOut(BaseModel):
    device_id: str
    bucket: str
    points: list[ReadingPoint]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ts: datetime
    type: str
    value: float | None
    detail: str | None


class CommandOut(BaseModel):
    id: uuid.UUID
    actuator: str
    payload: dict[str, Any]
    status: str
    error: str | None
    username: str | None
    created_at: datetime
    acked_at: datetime | None


class CommandResultOut(BaseModel):
    id: uuid.UUID
    status: Literal["ok", "failed", "timeout"]
    error: str | None


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    db: bool
    mqtt: bool


AlertKind = Literal["gas_leak", "high_temp", "high_humidity", "device_offline", "presence", "sensor_error"]
Severity = Literal["critical", "warning", "info"]


class AlertOut(BaseModel):
    id: int
    device_id: str
    kind: AlertKind
    severity: Severity
    status: Literal["active", "acknowledged", "resolved"]
    message: str
    value: float | None
    started_at: datetime
    updated_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    resolved_at: datetime | None
    notified: bool


class AlertRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: AlertKind
    enabled: bool
    severity: Severity
    threshold: float | None
    hysteresis: float
    duration_s: int
    notify: bool


class AlertRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    severity: Severity | None = None
    threshold: float | None = None
    hysteresis: float | None = Field(None, ge=0)
    duration_s: int | None = Field(None, ge=0, le=86400)
    notify: bool | None = None


class NotificationTestOut(BaseModel):
    sent: bool
    error: str | None


class ConfigRejection(BaseModel):
    detail: str | None
    at: datetime


class DeviceConfigOut(BaseModel):
    device_id: str
    config: dict[str, Any]  # desired config incl. `version`; firmware defaults when never sent
    is_default: bool
    applied_version: int | None  # `config_version` the device last reported in `state`
    synced: bool
    updated_at: datetime | None
    updated_by: str | None
    rejected: ConfigRejection | None  # device rejected the current config
