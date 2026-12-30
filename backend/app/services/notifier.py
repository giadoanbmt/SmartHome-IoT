"""Telegram notifications. Sending happens in background tasks so MQTT ingest is never delayed.

The bot token is part of the request URL, so errors are logged by type/status only, never with the URL.
"""

import asyncio
import logging
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

API = "https://api.telegram.org"
RETRIES = 3


class Notifier(Protocol):
    @property
    def enabled(self) -> bool: ...

    def send(self, text: str) -> None: ...

    async def send_now(self, text: str) -> str | None: ...

    async def aclose(self) -> None: ...


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str, transport: httpx.AsyncBaseTransport | None = None):
        self._token = token
        self._chat_id = chat_id
        self._client = httpx.AsyncClient(timeout=10, transport=transport)
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def enabled(self) -> bool:
        return bool(self._token and self._chat_id)

    def send(self, text: str) -> None:
        """Fire-and-forget (with retries)."""
        if not self.enabled:
            return
        task = asyncio.create_task(self._send_with_retries(text))
        self._tasks.add(task)  # keep a reference until done
        task.add_done_callback(self._tasks.discard)

    async def send_now(self, text: str) -> str | None:
        """Single attempt; returns None on success or a short error code (for the API test endpoint)."""
        if not self.enabled:
            return "telegram_not_configured"
        return await self._post(text)

    async def _send_with_retries(self, text: str) -> None:
        for attempt in range(RETRIES):
            error = await self._post(text)
            if error is None:
                return
            if error.startswith("http_4") and error != "http_429":
                break  # bad token/chat id: retrying will not help
            await asyncio.sleep(2**attempt)
        log.error("Telegram notification failed: %s", error)

    async def _post(self, text: str) -> str | None:
        try:
            r = await self._client.post(
                f"{API}/bot{self._token}/sendMessage",
                json={"chat_id": self._chat_id, "text": text, "disable_web_page_preview": True},
            )
        except httpx.HTTPError as e:
            return f"network_{type(e).__name__}"
        return None if r.status_code == 200 else f"http_{r.status_code}"

    async def aclose(self) -> None:
        for t in list(self._tasks):
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._client.aclose()
