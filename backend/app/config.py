from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from env vars (or backend/.env). See README for the list."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str  # postgresql+asyncpg://user:pw@host:5432/db

    mqtt_enabled: bool = True
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_backend_user: str = "backend"
    mqtt_backend_password: str = ""

    jwt_secret: str = Field(min_length=32)
    jwt_expire_minutes: int = Field(default=720, ge=5, le=60 * 24 * 30)

    cors_origins: list[str] = ["http://localhost:5173"]  # JSON list in env
    command_timeout_s: float = Field(default=5.0, gt=0, le=30)

    # Login throttle (in-memory, per process): failed attempts inside the sliding window
    login_max_failures_user: int = Field(default=5, ge=1)
    login_max_failures_ip: int = Field(default=20, ge=1)
    login_window_s: float = Field(default=900.0, gt=0)

    # Alerts / Telegram (notifications are disabled while token or chat id is empty)
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    alert_cooldown_s: int = Field(default=300, ge=0)  # no new notification for a kind resolved this recently
    alert_check_interval_s: float = Field(default=5.0, gt=0)  # silence watchdog period
    timezone: str = "Asia/Ho_Chi_Minh"  # used to format times in notifications

    # Data retention (see app/services/retention.py)
    retention_enabled: bool = True
    retention_interval_s: float = Field(default=3600.0, ge=10)
    retention_readings_days: int = Field(default=30, ge=1)  # raw readings
    retention_hourly_days: int = Field(default=365, ge=1)  # readings_hourly
    retention_events_days: int = Field(default=90, ge=1)  # commands, events, resolved alerts

    @model_validator(mode="after")
    def _mqtt_password_required(self) -> "Settings":
        if self.mqtt_enabled and not self.mqtt_backend_password:
            raise ValueError("MQTT_BACKEND_PASSWORD is required when MQTT_ENABLED is true")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
