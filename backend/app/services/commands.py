import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Command, Device
from app.mqtt.client import MqttUnavailable, Publisher
from app.mqtt.contract import ACTUATOR_CAPABILITY
from app.services.hub import Hub

log = logging.getLogger(__name__)


class DeviceNotFound(Exception):
    pass


class DeviceOffline(Exception):
    pass


class UnsupportedActuator(Exception):
    pass


@dataclass
class CommandResult:
    id: uuid.UUID
    status: str  # ok | failed | timeout
    error: str | None


class CommandService:
    """Publishes a command and waits for the device's ack (correlated by command id).

    The ack itself is persisted by the ingestor (so late acks are still recorded); this class only
    wakes up the waiting HTTP request.
    """

    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], publisher: Publisher, hub: Hub, timeout_s: float
    ):
        self._sm = sessionmaker
        self._publisher = publisher
        self._hub = hub
        self._timeout = timeout_s
        self._pending: dict[uuid.UUID, asyncio.Future[tuple[bool, str | None]]] = {}

    async def send(
        self, device_id: str, actuator: str, payload: dict[str, Any], user_id: int
    ) -> CommandResult:
        cmd_id = uuid.uuid4()
        async with self._sm() as s, s.begin():
            device = await s.get(Device, device_id)
            if device is None:
                raise DeviceNotFound(device_id)
            needed = ACTUATOR_CAPABILITY.get(actuator)
            if device.capabilities is not None and needed is not None and needed not in device.capabilities:
                raise UnsupportedActuator(actuator)  # unknown caps (NULL) = old firmware = allowed
            if not device.online:
                raise DeviceOffline(device_id)
            s.add(
                Command(id=cmd_id, device_id=device_id, actuator=actuator, payload=payload, user_id=user_id)
            )

        fut: asyncio.Future[tuple[bool, str | None]] = asyncio.get_running_loop().create_future()
        self._pending[cmd_id] = fut  # registered before publishing so a fast ack cannot be missed
        try:
            try:
                await self._publisher.publish(
                    f"home/{device_id}/cmd/{actuator}", json.dumps({"id": str(cmd_id), **payload}), qos=1
                )
            except MqttUnavailable:
                await self._finish(cmd_id, "failed", "mqtt_unavailable")
                raise
            try:
                ok, error = await asyncio.wait_for(asyncio.shield(fut), self._timeout)
                return CommandResult(cmd_id, "ok" if ok else "failed", error)
            except TimeoutError:
                await self._finish(cmd_id, "timeout", None)
                return CommandResult(cmd_id, "timeout", None)
        finally:
            self._pending.pop(cmd_id, None)

    def resolve(self, cmd_id: uuid.UUID, ok: bool, error: str | None) -> None:
        fut = self._pending.get(cmd_id)
        if fut is not None and not fut.done():
            fut.set_result((ok, error))

    async def _finish(self, cmd_id: uuid.UUID, status: str, error: str | None) -> None:
        async with self._sm() as s, s.begin():
            # Only a still-pending command is changed: an ack racing the timeout wins.
            res = await s.execute(
                update(Command)
                .where(Command.id == cmd_id, Command.status == "pending")
                .values(status=status, error=error)
                .returning(Command.device_id)
            )
            device_id = res.scalar_one_or_none()
        if device_id:
            self._hub.publish(
                {
                    "type": "command",
                    "device_id": device_id,
                    "data": {"id": str(cmd_id), "status": status, "error": error},
                }
            )
