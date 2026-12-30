"""WebSocket /api/ws?token=<jwt>: pushes snapshot, then telemetry/state/event/status/command messages.

Browsers cannot set headers on a WebSocket, hence the token in the query string. The server closes the
socket with code 4401 when the token is invalid or expires, and 4408 when the client is too slow.
"""

import contextlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.deps import load_active_user
from app.models import Device
from app.schemas import DeviceOut
from app.security import InvalidToken, decode_token

router = APIRouter(tags=["realtime"])

CLOSE_UNAUTHORIZED = 4401
CLOSE_TOO_SLOW = 4408


@router.websocket("/ws")
async def ws(websocket: WebSocket, token: str = "") -> None:
    app = websocket.app
    await websocket.accept()
    try:
        user_id, expires_at = decode_token(token, app.state.settings)
    except InvalidToken:
        await websocket.close(CLOSE_UNAUTHORIZED, "invalid_token")
        return
    async with app.state.db.sessionmaker() as s:
        if await load_active_user(s, user_id) is None:
            await websocket.close(CLOSE_UNAUTHORIZED, "invalid_token")
            return
        devices = [
            DeviceOut.model_validate(d).model_dump(mode="json")
            for d in await s.scalars(select(Device).order_by(Device.id))
        ]

    hub = app.state.hub
    sub = hub.subscribe()  # subscribe before sending the snapshot so nothing falls in between
    stop_reason: list[str] = []
    try:
        await websocket.send_json({"type": "snapshot", "data": devices})

        async def sender() -> None:
            while True:
                await websocket.send_json(await sub.queue.get())

        async def receiver() -> None:
            while True:
                await websocket.receive_text()  # client messages are ignored; this detects disconnects

        async def expiry() -> None:
            await anyio.sleep(max(0.0, (expires_at - datetime.now(UTC)).total_seconds()))

        # anyio task group (Starlette's concurrency model): when any branch ends, the others are cancelled,
        # and an outside cancellation (client gone, server shutdown) tears all of them down cleanly.
        async with anyio.create_task_group() as tg:

            async def until_done(name: str, fn: Callable[[], Awaitable[object]]) -> None:
                try:
                    await fn()
                except (WebSocketDisconnect, RuntimeError):  # RuntimeError: send on a closed socket
                    pass
                stop_reason.append(name)
                tg.cancel_scope.cancel()

            tg.start_soon(until_done, "sender", sender)
            tg.start_soon(until_done, "disconnect", receiver)
            tg.start_soon(until_done, "expiry", expiry)
            tg.start_soon(until_done, "overflow", sub.overflowed.wait)

        reason = stop_reason[0] if stop_reason else None
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            if reason == "expiry":
                await websocket.close(CLOSE_UNAUTHORIZED, "token_expired")
            elif reason == "overflow":
                await websocket.close(CLOSE_TOO_SLOW, "too_slow")
    except (WebSocketDisconnect, RuntimeError):
        pass  # client went away while we sent the snapshot
    finally:
        hub.unsubscribe(sub)
