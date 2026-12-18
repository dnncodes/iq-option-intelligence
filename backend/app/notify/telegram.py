"""Minimal Telegram Bot API client.

Security rules implemented here:
- The bot token appears only inside the request URL, and every error this module
  raises is rewritten so the URL (and therefore the token) never reaches a log or a
  traceback. httpx errors are replaced by their class name for that reason.
- Retries only on rate limits (429) and server errors (5xx), honouring Retry-After.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable

import httpx

API_BASE = "https://api.telegram.org"
TOKEN_PATTERN = re.compile(r"[0-9]{5,15}:[A-Za-z0-9_-]{20,}")
MAX_ATTEMPTS = 3


class TelegramError(RuntimeError):
    """A message could not be delivered. The text never contains the bot token."""


class TelegramBot:
    def __init__(
        self,
        token: str,
        chat_id: str,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 10.0,
    ) -> None:
        if not TOKEN_PATTERN.fullmatch(token):
            # Deliberately does not echo the value.
            raise ValueError("TELEGRAM_BOT_TOKEN does not have the expected format")
        self._token = token
        self._chat_id = chat_id
        self._sleep = sleep
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def _url(self, method: str) -> str:
        return f"{API_BASE}/bot{self._token}/{method}"

    def _call(self, method: str, data: dict[str, str] | None = None) -> dict:
        last_problem = "no attempt made"
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self._client.post(self._url(method), data=data)
            except httpx.HTTPError as exc:
                last_problem = f"network error ({type(exc).__name__})"
                self._sleep(2 ** attempt)
                continue
            body = _json_or_empty(response)
            if response.status_code == 200 and body.get("ok") is True:
                return body
            description = str(body.get("description", "no description"))
            if response.status_code == 429 or response.status_code >= 500:
                last_problem = f"HTTP {response.status_code}: {description}"
                retry_after = _retry_after(response, default=2 ** attempt)
                self._sleep(retry_after)
                continue
            raise TelegramError(f"Telegram refused the request: HTTP {response.status_code}: "
                                f"{description}")
        raise TelegramError(
            f"Telegram request failed after {MAX_ATTEMPTS} attempts: {last_problem}")

    def send(self, text: str) -> int:
        """Post a plain-text message and return Telegram's message id."""
        body = self._call("sendMessage", {
            "chat_id": self._chat_id,
            "text": text,
            "disable_web_page_preview": "true",
        })
        message_id = body["result"]["message_id"]
        if not isinstance(message_id, int):
            raise TelegramError("Telegram returned an unexpected message id")
        return message_id

    def check(self) -> str:
        """Read-only check that the token works. Returns the bot's username."""
        body = self._call("getMe")
        return str(body["result"].get("username", "unknown"))

    def close(self) -> None:
        self._client.close()


def _json_or_empty(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _retry_after(response: httpx.Response, default: float) -> float:
    try:
        return max(0.0, min(float(response.headers.get("Retry-After", default)), 60.0))
    except ValueError:
        return default
