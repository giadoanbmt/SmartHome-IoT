"""Test fixtures. Run only through ~/.claude/hooks/safe-test.py, which injects backend/.env.testing.

The schema is created from the models on the isolated test database; MQTT is replaced by FakePublisher.
"""

import json
import os
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app import models  # noqa: F401
from app.config import Settings
from app.db import Base
from app.main import create_app
from app.models import Device, User
from app.mqtt.client import MqttUnavailable
from app.security import hash_password

TABLES = "alerts, alert_rules, commands, device_events, readings, readings_hourly, devices, users"


class FakePublisher:
    def __init__(self) -> None:
        self.connected = True
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.retained: dict[str, dict[str, Any]] = {}
        self.on_publish: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None

    async def publish(self, topic: str, payload: str | bytes, qos: int = 1, retain: bool = False) -> None:
        if not self.connected:
            raise MqttUnavailable("fake: disconnected")
        data = json.loads(payload)
        self.sent.append((topic, data))
        if retain:
            self.retained[topic] = data
        if self.on_publish:
            await self.on_publish(topic, data)


class FakeNotifier:
    def __init__(self) -> None:
        self.enabled = True
        self.sent: list[str] = []
        self.send_now_error: str | None = None

    def send(self, text: str) -> None:
        if self.enabled:
            self.sent.append(text)

    async def send_now(self, text: str) -> str | None:
        if not self.enabled:
            return "telegram_not_configured"
        self.sent.append(text)
        return self.send_now_error

    async def aclose(self) -> None:
        pass


@pytest.fixture(scope="session")
def settings() -> Settings:
    url = os.environ.get("DATABASE_URL", "")
    db_name = url.rsplit("/", 1)[-1]
    if not db_name.endswith("_test"):  # second guard on top of safe-test.py
        pytest.exit(f"refusing to run against non-test database {db_name!r}", returncode=2)
    return Settings(
        _env_file=None,  # never read backend/.env in tests
        database_url=url,
        jwt_secret="test-secret-" + "x" * 32,
        mqtt_enabled=False,
        command_timeout_s=0.5,
    )


@pytest.fixture(scope="session")
async def app(settings: Settings):
    # Schema first: app startup already reads tables (alert rules).
    setup_engine = create_async_engine(settings.database_url)
    async with setup_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await setup_engine.dispose()

    application = create_app(settings, publisher=FakePublisher(), notifier=FakeNotifier())
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture(autouse=True)
async def _clean(app):
    async with app.state.db.engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    pub: FakePublisher = app.state.publisher
    pub.sent.clear()
    pub.retained.clear()
    pub.on_publish = None
    pub.connected = True
    notifier: FakeNotifier = app.state.notifier
    notifier.sent.clear()
    notifier.enabled = True
    notifier.send_now_error = None
    app.state.login_throttle.reset()
    await app.state.alerts.load_rules()  # back to defaults, clears duration timers


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def publisher(app) -> FakePublisher:
    return app.state.publisher


@pytest.fixture
def notifier(app) -> FakeNotifier:
    return app.state.notifier


async def create_user(
    app, username: str, role: str = "viewer", password: str = "password-123", active=True
) -> User:
    async with app.state.db.sessionmaker() as s, s.begin():
        user = User(username=username, password_hash=hash_password(password), role=role, is_active=active)
        s.add(user)
    return user


async def create_device(app, device_id: str = "esp32-01", online: bool = True) -> None:
    async with app.state.db.sessionmaker() as s, s.begin():
        s.add(Device(id=device_id, name=device_id, online=online))


async def auth_headers(client: AsyncClient, username: str, password: str = "password-123") -> dict[str, str]:
    r = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def admin_headers(app, client) -> dict[str, str]:
    await create_user(app, "admin", role="admin")
    return await auth_headers(client, "admin")


@pytest.fixture
async def viewer_headers(app, client) -> dict[str, str]:
    await create_user(app, "viewer", role="viewer")
    return await auth_headers(client, "viewer")


async def ingest(app, topic: str, payload: dict[str, Any] | str | bytes, retained: bool = False) -> None:
    if isinstance(payload, dict):
        payload = json.dumps(payload)
    if isinstance(payload, str):
        payload = payload.encode()
    await app.state.ingestor.handle(topic, payload, retained)
