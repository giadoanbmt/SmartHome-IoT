import asyncio
import logging
from typing import Any

log = logging.getLogger(__name__)

QUEUE_SIZE = 200


class Subscriber:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self.overflowed = asyncio.Event()


class Hub:
    """Fan-out of realtime messages to WebSocket clients.

    Each client has its own bounded queue, so one slow browser never delays ingest or other clients;
    a client whose queue fills up is flagged and disconnected by its handler (it reconnects and resyncs).
    """

    def __init__(self) -> None:
        self._subs: set[Subscriber] = set()

    def subscribe(self) -> Subscriber:
        sub = Subscriber()
        self._subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subs.discard(sub)

    @property
    def size(self) -> int:
        return len(self._subs)

    def publish(self, message: dict[str, Any]) -> None:
        for sub in list(self._subs):
            try:
                sub.queue.put_nowait(message)
            except asyncio.QueueFull:
                log.warning("websocket client too slow, dropping it")
                sub.overflowed.set()
                self._subs.discard(sub)
