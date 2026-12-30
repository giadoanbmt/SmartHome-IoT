import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Protocol

import aiomqtt

from app.config import Settings

log = logging.getLogger(__name__)

MessageHandler = Callable[[str, bytes, bool], Awaitable[None]]


class MqttUnavailable(Exception):
    pass


class Publisher(Protocol):
    @property
    def connected(self) -> bool: ...

    async def publish(self, topic: str, payload: str | bytes, qos: int = 1, retain: bool = False) -> None: ...


class MqttService:
    """Keeps one connection to the broker, reconnecting forever, and dispatches every uplink message."""

    SUBSCRIPTION = "home/+/+"  # telemetry/state/event/ack/status (config is ours; cmd/* is one level deeper)

    def __init__(self, settings: Settings, on_message: MessageHandler):
        self._settings = settings
        self._on_message = on_message
        self._client: aiomqtt.Client | None = None

    @property
    def connected(self) -> bool:
        return self._client is not None

    async def publish(self, topic: str, payload: str | bytes, qos: int = 1, retain: bool = False) -> None:
        client = self._client
        if client is None:
            raise MqttUnavailable("not connected to the MQTT broker")
        try:
            await client.publish(topic, payload, qos=qos, retain=retain)
        except aiomqtt.MqttError as e:
            raise MqttUnavailable(str(e)) from e

    async def run(self) -> None:
        s = self._settings
        backoff = 1.0
        while True:
            try:
                async with aiomqtt.Client(
                    hostname=s.mqtt_host,
                    port=s.mqtt_port,
                    username=s.mqtt_backend_user,
                    password=s.mqtt_backend_password,
                    identifier=f"smarthome-backend-{uuid.uuid4().hex[:8]}",
                    keepalive=30,
                ) as client:
                    await client.subscribe(self.SUBSCRIPTION, qos=1)
                    self._client = client
                    backoff = 1.0
                    log.info("MQTT connected to %s:%s", s.mqtt_host, s.mqtt_port)
                    async for msg in client.messages:
                        payload = msg.payload if isinstance(msg.payload, bytes) else str(msg.payload).encode()
                        try:
                            await self._on_message(msg.topic.value, payload, bool(msg.retain))
                        except Exception:
                            log.exception("failed to handle message on %s", msg.topic.value)
            except aiomqtt.MqttError as e:
                log.warning("MQTT connection lost (%s); retrying in %.0fs", e, backoff)
            finally:
                self._client = None
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)
