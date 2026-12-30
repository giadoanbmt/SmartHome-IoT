"""App factory. Run: uv run uvicorn app.main:create_app --factory --reload"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import alerts, auth, config, devices, realtime, system
from app.config import Settings, get_settings
from app.db import Database
from app.mqtt.client import MqttService, Publisher
from app.services.alerts import AlertEngine, utcnow
from app.services.commands import CommandService
from app.services.hub import Hub
from app.services.ingest import Ingestor
from app.services.login_throttle import LoginThrottle
from app.services.notifier import Notifier, TelegramNotifier
from app.services.retention import RetentionService

log = logging.getLogger(__name__)


async def _watchdog(engine: AlertEngine, interval_s: float) -> None:
    while True:
        await asyncio.sleep(interval_s)
        try:
            await engine.check_silence(utcnow())
        except Exception:
            log.exception("alert watchdog failed")


async def _retention_loop(service: RetentionService, interval_s: float) -> None:
    while True:
        try:
            await service.run_once(utcnow())
        except Exception:
            log.exception("retention run failed")
        await asyncio.sleep(interval_s)


def create_app(
    settings: Settings | None = None, publisher: Publisher | None = None, notifier: Notifier | None = None
) -> FastAPI:
    """Tests pass `publisher` (no broker connection is made) and `notifier` (no Telegram calls)."""
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(settings.database_url)
        hub = Hub()
        tasks: list[asyncio.Task[None]] = []

        # The ingestor needs the command service and the MQTT service needs the ingestor: wire lazily.
        ingestor_ref: list[Ingestor] = []

        async def on_message(topic: str, payload: bytes, retained: bool) -> None:
            await ingestor_ref[0].handle(topic, payload, retained)

        pub: Publisher
        if publisher is not None:
            pub = publisher
        else:
            pub = MqttService(settings, on_message)
        commands = CommandService(db.sessionmaker, pub, hub, settings.command_timeout_s)
        notif = notifier or TelegramNotifier(settings.telegram_bot_token, settings.telegram_chat_id)
        if not notif.enabled:
            log.info("Telegram notifications disabled (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set)")
        engine = AlertEngine(db.sessionmaker, hub, notif, settings.alert_cooldown_s, settings.timezone)
        await engine.load_rules()
        ingestor = Ingestor(db.sessionmaker, hub, commands, engine)
        ingestor_ref.append(ingestor)

        retention = RetentionService(
            db.sessionmaker,
            settings.retention_readings_days,
            settings.retention_hourly_days,
            settings.retention_events_days,
        )
        app.state.retention = retention

        app.state.settings = settings
        app.state.db = db
        app.state.hub = hub
        app.state.publisher = pub
        app.state.commands = commands
        app.state.ingestor = ingestor
        app.state.alerts = engine
        app.state.notifier = notif
        app.state.login_throttle = LoginThrottle(
            settings.login_max_failures_user, settings.login_max_failures_ip, settings.login_window_s
        )

        if isinstance(pub, MqttService) and settings.mqtt_enabled:
            tasks.append(asyncio.create_task(pub.run(), name="mqtt"))
            tasks.append(
                asyncio.create_task(_watchdog(engine, settings.alert_check_interval_s), name="watchdog")
            )
        if publisher is None and settings.retention_enabled:  # tests inject a publisher: no background job
            tasks.append(
                asyncio.create_task(
                    _retention_loop(retention, settings.retention_interval_s), name="retention"
                )
            )
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            for t in tasks:
                with contextlib.suppress(asyncio.CancelledError):
                    await t
            await notif.aclose()
            await db.dispose()

    app = FastAPI(title="Smart Home API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    api = APIRouter(prefix="/api")
    for r in (system.router, auth.router, devices.router, config.router, alerts.router, realtime.router):
        api.include_router(r)
    app.include_router(api)
    return app
