"""WebSocket tests use Starlette's sync TestClient in a worker thread (it runs its own event loop)."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.security import create_token
from tests.conftest import FakeNotifier, FakePublisher, create_device, create_user


async def in_thread(fn: Callable[..., Any], *args: Any) -> Any:
    # Not asyncio.to_thread: copying our contextvars into the thread makes the TestClient's anyio
    # cancel scope cancel this test's task when it exits.
    return await asyncio.get_running_loop().run_in_executor(None, fn, *args)


def _run_ws(settings, token: str):
    app = create_app(settings, publisher=FakePublisher(), notifier=FakeNotifier())
    received = []
    with TestClient(app) as tc, tc.websocket_connect(f"/api/ws?token={token}") as ws:
        received.append(ws.receive_json())  # snapshot
        tc.portal.call(
            app.state.ingestor.handle, "home/esp32-01/telemetry", json.dumps({"temp_c": 25.5}).encode(), False
        )
        received.append(ws.receive_json())
    return received


async def test_ws_snapshot_then_live_messages(app, settings):
    await create_user(app, "alice")
    await create_device(app)
    token, _ = create_token(1, settings)
    snapshot, live = await in_thread(_run_ws, settings, token)
    assert snapshot["type"] == "snapshot" and snapshot["data"][0]["id"] == "esp32-01"
    assert live["type"] == "telemetry" and live["data"]["temp_c"] == 25.5


def _connect_with(settings, token: str) -> int:
    app = create_app(settings, publisher=FakePublisher(), notifier=FakeNotifier())
    with TestClient(app) as tc, tc.websocket_connect(f"/api/ws?token={token}") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        return exc.value.code


async def test_ws_rejects_bad_token(app, settings):
    assert await in_thread(_connect_with, settings, "garbage") == 4401
    token, _ = create_token(42, settings)  # user does not exist
    assert await in_thread(_connect_with, settings, token) == 4401


def _wait_for_close(settings, token: str) -> tuple[int, str | None]:
    app = create_app(settings, publisher=FakePublisher(), notifier=FakeNotifier())
    with TestClient(app) as tc, tc.websocket_connect(f"/api/ws?token={token}") as ws:
        assert ws.receive_json()["type"] == "snapshot"
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        return exc.value.code, exc.value.reason


async def test_ws_closes_when_token_expires(app, settings):
    await create_user(app, "alice")
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": "1", "iat": now, "exp": now + timedelta(seconds=3), "typ": "access"},  # exp is whole seconds
        settings.jwt_secret,
        algorithm="HS256",
    )
    assert await in_thread(_wait_for_close, settings, token) == (4401, "token_expired")
