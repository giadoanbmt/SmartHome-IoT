"""Pydantic models for docs/mqtt-contract.md. Keep in sync with the contract."""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEVICE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MIN_DEVICE_TS = datetime(2024, 1, 1, tzinfo=UTC)
MAX_CLOCK_SKEW = timedelta(minutes=5)


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ts: int | None = None


class TelemetryIn(_In):
    temp_c: float | None = Field(None, ge=-40, le=125)
    humidity: float | None = Field(None, ge=0, le=100)
    gas_raw: int | None = Field(None, ge=0, le=4095)
    light_raw: int | None = Field(None, ge=0, le=4095)
    light_pct: int | None = Field(None, ge=0, le=100)
    distance_cm: float | None = Field(None, ge=0, le=1000)
    gas_warmup: bool = False
    rssi: int | None = None
    uptime_s: int | None = None


# Capability names announced in `state.capabilities`; unknown strings are accepted (forward compat).
FULL_HOME_CAPABILITIES = ("door", "presence", "light_analog", "rgb", "relay", "buzzer", "lcd")
# Absent `capabilities` = old firmware = the full home set.
ACTUATOR_CAPABILITY = {"door": "door", "relay": "relay", "rgb": "rgb", "buzzer": "buzzer"}


class StateIn(_In):
    variant: str | None = Field(None, max_length=32)
    capabilities: list[Annotated[str, Field(max_length=32)]] | None = Field(None, max_length=32)
    door: Literal["open", "closed", "moving"] | None = None  # absent without the `door` capability
    door_angle: int | None = None
    relay: bool
    rgb: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    rgb_brightness: int = Field(ge=0, le=100)
    buzzer: bool
    gas_alarm: bool
    presence: bool
    yard_light: bool = False
    auto_light: bool = False
    config_version: int = 0


EventType = Literal[
    "boot",
    "gas_alarm",
    "gas_clear",
    "presence_detected",
    "presence_cleared",
    "sensor_error",
    "config_rejected",
]


class EventIn(_In):
    type: EventType
    value: float | None = None
    detail: str | None = Field(None, max_length=255)


class AckIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: uuid.UUID | None
    ok: bool
    error: str | None = Field(None, max_length=64)


# ---- server -> device commands ----


class DoorCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)  # no "yes" -> True coercion
    action: Literal["open", "close"]


class RelayCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)  # no "yes" -> True coercion
    on: bool


class RgbCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)  # no "yes" -> True coercion
    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    brightness: int | None = Field(None, ge=0, le=100)


class BuzzerCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)  # no "yes" -> True coercion
    on: bool


Actuator = Literal["door", "relay", "rgb", "buzzer"]
COMMAND_MODELS: dict[str, type[BaseModel]] = {
    "door": DoorCommand,
    "relay": RelayCommand,
    "rgb": RgbCommand,
    "buzzer": BuzzerCommand,
}


def resolve_ts(ts_ms: int | None, now: datetime) -> datetime:
    """Device timestamp if plausible (NTP synced, not in the future), else server receive time."""
    if ts_ms is None:
        return now
    try:
        ts = datetime.fromtimestamp(ts_ms / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return now
    if ts < MIN_DEVICE_TS or ts > now + MAX_CLOCK_SKEW:
        return now
    return ts


class DeviceConfigIn(BaseModel):
    """Full device config (without `version`, which the server assigns). Ranges = firmware configFromJson."""

    model_config = ConfigDict(extra="forbid", strict=True)
    gas_threshold: int = Field(ge=100, le=4095)
    gas_hysteresis: int = Field(ge=0, le=4095)
    auto_light: bool
    light_threshold_pct: int = Field(ge=0, le=100)
    auto_fan_on_gas: bool
    presence_distance_cm: float = Field(ge=2, le=400)
    auto_open_gate: bool
    telemetry_interval_ms: int = Field(ge=500, le=60000)

    @model_validator(mode="after")
    def _hysteresis_below_threshold(self) -> "DeviceConfigIn":
        if self.gas_hysteresis >= self.gas_threshold:
            raise ValueError("gas_hysteresis_ge_threshold")
        return self


# Firmware defaults (firmware/include/device_config.h); used until a config has been sent.
DEFAULT_DEVICE_CONFIG = DeviceConfigIn(
    gas_threshold=1500,
    gas_hysteresis=200,
    auto_light=True,
    light_threshold_pct=25,
    auto_fan_on_gas=True,
    presence_distance_cm=30,
    auto_open_gate=False,
    telemetry_interval_ms=2000,
)
