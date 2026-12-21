"""Live IQ Option adapter, built only on the verified formats.

Verified (see docs/provider-verification.md):
- `authenticate` with `msg.ssid` -> reply `authenticated` with `msg` true.
- `subscribeMessage` / `candle-generated` (`active_id`, size 1) -> `candle-generated` frames.
- `sendMessage` / `get-initialization-data` v3.0 -> `initialization-data`, with actives keyed by id.

Not used: heartbeat and timeSync replies, because their format is not verified.
A stalled feed is detected by the absence of CANDLE frames. Other traffic, such as the
server's timeSync, does not count as proof that the candle stream is alive.

The adapter refuses to start unless MARKET_DATA_ENABLED is on.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TypeVar

import websockets
from websockets.exceptions import ConnectionClosed

from app.logging_setup import register_secret
from app.market.candles import SecondBar, SecondBarStore, parse_candle_frame
from app.market.reconnect import (
    BackoffPolicy,
    CircuitBreaker,
    CircuitState,
    record_session_end,
)

log = logging.getLogger(__name__)

T = TypeVar("T")

ORIGIN = "https://iqoption.com"
PROTOCOL = 3
CATALOGUE_SECTIONS = ("binary", "turbo", "blitz")
CATALOGUE_TIMEOUT = 30.0


class AuthenticationError(Exception):
    """The server did not confirm the session. Not retried."""


class AdapterState:
    STOPPED = "STOPPED"
    CONNECTING = "CONNECTING"
    LIVE = "LIVE"
    RECONNECTING = "RECONNECTING"
    AUTH_FAILED = "AUTH_FAILED"
    CIRCUIT_OPEN = "CIRCUIT_OPEN"


@dataclass(frozen=True)
class CatalogueEntry:
    active_id: int
    name: str
    section: str
    enabled: bool
    is_suspended: bool


async def open_authenticated(endpoint: str, ssid: str, timeout: float = 10.0):
    """Open the socket and wait for the server to confirm the session."""
    ws = await websockets.connect(
        endpoint,
        open_timeout=timeout,
        ping_interval=None,
        max_size=2**24,
        additional_headers={"Origin": ORIGIN},
    )
    try:
        now = int(time.time())
        await ws.send(
            json.dumps(
                {
                    "name": "authenticate",
                    "request_id": str(now),
                    "local_time": now,
                    "msg": {"ssid": ssid, "protocol": PROTOCOL},
                }
            )
        )
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("no authenticated reply")
            obj = json.loads(await asyncio.wait_for(ws.recv(), remaining))
            if obj.get("name") == "authenticated":
                if obj.get("msg") is True:
                    return ws
                raise AuthenticationError("server did not confirm the session")
    except BaseException:
        await ws.close()
        raise


def parse_catalogue(msg: dict) -> list[CatalogueEntry]:
    """Flatten the initialization-data actives, one entry per id."""
    found: dict[int, CatalogueEntry] = {}
    for section in CATALOGUE_SECTIONS:
        body = msg.get(section) or {}
        for key, active in (body.get("actives") or {}).items():
            active_id = int(active.get("id", key))
            found.setdefault(
                active_id,
                CatalogueEntry(
                    active_id=active_id,
                    name=str(active.get("name", "")),
                    section=section,
                    enabled=bool(active.get("enabled")),
                    is_suspended=bool(active.get("is_suspended")),
                ),
            )
    return sorted(found.values(), key=lambda e: e.active_id)


async def wait_for_reply(ws, accept: Callable[[str | bytes], T | None], timeout: float,
                         what: str) -> T:
    """Return the first frame that `accept` turns into a value, within one overall deadline.

    `accept` receives the raw frame and returns None for frames that are not its reply, which
    are skipped. A deadline for the whole wait, not per frame, means unrelated traffic cannot
    keep the wait alive forever.
    """
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"no {what} reply")
        try:
            raw = await asyncio.wait_for(ws.recv(), remaining)
        except TimeoutError:
            raise TimeoutError(f"no {what} reply") from None
        found = accept(raw)
        if found is not None:
            return found


def initialization_from_reply(raw: str | bytes) -> list[CatalogueEntry] | None:
    """The catalogue if `raw` is an `initialization-data` frame, otherwise None.

    Non-JSON frames and other message names are skipped. A reply whose body is not an object
    raises ValueError.
    """
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict) or obj.get("name") != "initialization-data":
        return None
    msg = obj.get("msg")
    if not isinstance(msg, dict):
        raise ValueError("malformed initialization-data reply")
    return parse_catalogue(msg)


async def fetch_catalogue(endpoint: str, ssid: str) -> list[CatalogueEntry]:
    """One-off request for the instrument catalogue."""
    ws = await open_authenticated(endpoint, ssid)
    try:
        await ws.send(
            json.dumps(
                {
                    "name": "sendMessage",
                    "request_id": "catalogue",
                    "local_time": int(time.time()),
                    "msg": {"name": "get-initialization-data", "version": "3.0", "body": {}},
                }
            )
        )
        return await wait_for_reply(ws, initialization_from_reply, CATALOGUE_TIMEOUT,
                                    "initialization-data")
    finally:
        await ws.close()


class IQLiveAdapter:
    def __init__(
        self,
        endpoint: str,
        ssid: str,
        active_ids: Iterable[int],
        *,
        enabled: bool,
        backoff: BackoffPolicy | None = None,
        breaker: CircuitBreaker | None = None,
        stall_seconds: float = 15.0,
        healthy_seconds: float = 60.0,
        store_seconds: int = 600,
        max_queue: int = 5000,
    ) -> None:
        if not enabled:
            raise RuntimeError("market data is disabled (MARKET_DATA_ENABLED=false)")
        ids = tuple(active_ids)
        if not ids:
            raise ValueError("at least one active id is required")
        register_secret(ssid)
        self._endpoint = endpoint
        self._ssid = ssid
        self._active_ids = ids
        self._backoff = backoff or BackoffPolicy()
        self._breaker = breaker or CircuitBreaker(max_failures=8)
        self._stall = stall_seconds
        self._healthy = healthy_seconds
        self._reached_live = False
        self._live_since = 0.0
        self._last_candle_at = 0.0
        self._stop = asyncio.Event()
        self.stores: dict[int, SecondBarStore] = {i: SecondBarStore(store_seconds) for i in ids}
        self.queue: asyncio.Queue[SecondBar] = asyncio.Queue(maxsize=max_queue)
        self.state = AdapterState.STOPPED
        self.reconnects = 0
        self.frames_rejected = 0
        self.bars_received = 0
        self.bars_dropped = 0
        self.last_bar_at: float | None = None

    def stop(self) -> None:
        self._stop.set()

    def is_stale(self, max_age_seconds: float) -> bool:
        if self.last_bar_at is None:
            return True
        return time.time() - self.last_bar_at > max_age_seconds

    async def run(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            try:
                await self._session()
            except AuthenticationError:
                self.state = AdapterState.AUTH_FAILED
                log.error("authentication rejected; not retrying")
                return
            except (OSError, ConnectionClosed, TimeoutError, ValueError,
                    websockets.InvalidHandshake) as exc:
                log.warning("feed interrupted: %s", type(exc).__name__)
            except Exception:
                # Last resort: never let an unexpected error end a long run silently.
                log.exception("unexpected feed error; reconnecting")
            live_seconds = time.monotonic() - self._live_since if self._reached_live else 0.0
            attempt = record_session_end(self._breaker, attempt, live_seconds, self._healthy)
            if self._breaker.state == CircuitState.OPEN:
                self.state = AdapterState.CIRCUIT_OPEN
                log.error("circuit open after repeated failures")
                return
            attempt += 1
            self.reconnects += 1
            self.state = AdapterState.RECONNECTING
            delay = self._backoff.delay_for(attempt)
            try:
                await asyncio.wait_for(self._stop.wait(), delay)
            except TimeoutError:
                pass
        self.state = AdapterState.STOPPED

    async def _session(self) -> None:
        self._reached_live = False
        self.state = AdapterState.CONNECTING
        ws = await open_authenticated(self._endpoint, self._ssid)
        try:
            for active_id in self._active_ids:
                await ws.send(
                    json.dumps(
                        {
                            "name": "subscribeMessage",
                            "msg": {
                                "name": "candle-generated",
                                "params": {"routingFilters": {"active_id": active_id, "size": 1}},
                            },
                        }
                    )
                )
            self.state = AdapterState.LIVE
            self._reached_live = True
            self._live_since = time.monotonic()
            self._last_candle_at = time.monotonic()
            while not self._stop.is_set():
                try:
                    raw = await asyncio.wait_for(ws.recv(), 1.0)
                except TimeoutError:
                    raw = None
                if raw is not None:
                    self._handle(raw)
                # Checked on every pass: frequent non-candle traffic must not hide a stall.
                if time.monotonic() - self._last_candle_at > self._stall:
                    raise TimeoutError("feed stalled: no candle frames")
        finally:
            await ws.close()

    def _handle(self, raw: str | bytes) -> None:
        try:
            obj = json.loads(raw)
        except ValueError:
            self.frames_rejected += 1
            return
        if not isinstance(obj, dict) or obj.get("name") != "candle-generated":
            return
        try:
            bar = parse_candle_frame(obj["msg"])
        except (ValueError, KeyError, TypeError):
            self.frames_rejected += 1
            return
        store = self.stores.get(bar.active_id)
        if store is None:
            self.frames_rejected += 1
            return
        store.add(bar)
        self.bars_received += 1
        self.last_bar_at = time.time()
        self._last_candle_at = time.monotonic()
        try:
            self.queue.put_nowait(bar)
        except asyncio.QueueFull:
            self.bars_dropped += 1  # counted, never silent
