"""Backfill historical candles from the provider into candles_history.

    python -m app.market.backfill --active 1861 --size 60 --days 7

Uses the `get-candles` v2 request, verified on 2026-12-18 (see docs/provider-verification.md):
the server answers with up to 500 candles per request, newest first in the window we ask for.
Paging walks backwards from now until the requested start. Each row is validated against the
OHLC invariant before it is stored. Rows are inserted with INSERT OR IGNORE, so re-running a
backfill never changes stored data.

Needs IQ_SSID in .env. Needs MARKET_DATA_ENABLED=true, because this is market data access.
The function returns counts only. Credentials and account content are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import sqlite3
import time
from contextlib import aclosing
from dataclasses import dataclass, field
from pathlib import Path

from app.config import get_settings, sqlite_path
from app.logging_setup import configure_logging, register_secret
from app.market.iq_adapter import open_authenticated, wait_for_reply
from app.storage.migrations import apply_migrations

log = logging.getLogger(__name__)

PAGE = 500
SOURCE = "get-candles/v2"
REPLY_TIMEOUT = 20.0


@dataclass
class Page:
    rows: list[tuple] = field(default_factory=list)
    rejected: int = 0


def candle_ts(c: object) -> int | None:
    """Open time of a raw candle in epoch seconds, or None if it has no usable 'from'."""
    try:
        ts = c["from"]  # type: ignore[index]
        if isinstance(ts, bool):
            return None
        value = float(ts)
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    if not math.isfinite(value):
        return None
    return int(value)


def _finite(*values: float | None) -> bool:
    return all(v is None or math.isfinite(v) for v in values)


def parse_history_candles(candles: list[dict], active_id: int, size: int) -> Page:
    """Validate raw candles and return insertable rows. Invalid candles are counted, not stored."""
    page = Page()
    for c in candles:
        ts = candle_ts(c)
        try:
            o, h, lo, cl = float(c["open"]), float(c["max"]), float(c["min"]), float(c["close"])
            vol = float(c["volume"]) if c.get("volume") is not None else None
        except (KeyError, TypeError, ValueError, AttributeError):
            page.rejected += 1
            continue
        if ts is None or not _finite(o, h, lo, cl, vol):
            page.rejected += 1
            continue
        if not (0 < lo <= min(o, cl) and max(o, cl) <= h):
            page.rejected += 1
            continue
        if vol is not None and vol < 0:
            page.rejected += 1
            continue
        page.rows.append((active_id, size, ts, o, h, lo, cl, vol))
    return page


def in_window(rows: list[tuple], start_ts: int) -> list[tuple]:
    """Rows whose open time is at or after the requested start.

    The last page can reach past the start, so its older rows are dropped here.
    """
    return [r for r in rows if r[2] >= start_ts]


def next_cursor(candles: list[object], size: int, start_ts: int) -> int | None:
    """Where the next page must end, or None when paging is finished.

    Malformed candles are ignored here; parse_history_candles counts them. If no candle has a
    usable open time there is nothing to walk from, so paging stops.
    """
    stamps = [t for t in (candle_ts(c) for c in candles) if t is not None]
    if not stamps:
        return None
    oldest = min(stamps)
    if oldest <= start_ts:
        return None
    return oldest - size


def store_rows(conn: sqlite3.Connection, rows: list[tuple]) -> int:
    """Insert rows, ignoring duplicates. Returns how many were new."""
    before = conn.total_changes
    conn.executemany(
        """INSERT OR IGNORE INTO candles_history
           (instrument_id, size, from_ts, open, high, low, close, volume, source)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(*r, SOURCE) for r in rows],
    )
    return conn.total_changes - before


async def fetch_pages(endpoint: str, ssid: str, active_id: int, size: int,
                      start_ts: int, end_ts: int, max_pages: int = 10_000):
    """Yield (candles, reply) pages walking backwards from end_ts until start_ts."""
    ws = await open_authenticated(endpoint, ssid)
    try:
        to = end_ts
        for _ in range(max_pages):
            rid = f"bf{to}"
            await ws.send(json.dumps({
                "name": "sendMessage", "request_id": rid, "local_time": int(time.time()),
                "msg": {"name": "get-candles", "version": "2.0",
                        "body": {"active_id": active_id, "size": size, "to": to,
                                 "count": PAGE}},
            }))
            candles = await _wait_candles(ws, rid)
            if not candles:
                return
            yield candles
            following = next_cursor(candles, size, start_ts)
            if following is None:
                return
            to = following
    finally:
        await ws.close()


def candles_from_reply(raw: str | bytes, rid: str) -> list[dict] | None:
    """The candle list if `raw` is the `candles` reply to request `rid`, otherwise None.

    Non-JSON frames and replies to other requests are skipped, as the live adapter skips the
    frames it does not use, so one stray frame cannot abort a backfill. A reply for `rid` with a
    malformed body is a protocol error and raises ValueError.
    """
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict) or obj.get("name") != "candles" or obj.get("request_id") != rid:
        return None
    msg = obj.get("msg")
    candles = msg.get("candles") if isinstance(msg, dict) else None
    if not isinstance(candles, list):
        raise ValueError(f"malformed candles reply for request {rid}")
    return candles


async def _wait_candles(ws, rid: str) -> list[dict]:
    return await wait_for_reply(ws, lambda raw: candles_from_reply(raw, rid), REPLY_TIMEOUT,
                                f"candles for request {rid}")


async def backfill(database_url: str, endpoint: str, ssid: str, active_id: int,
                   size: int, days: float) -> dict[str, object]:
    end_ts = int(time.time())
    start_ts = end_ts - int(days * 86400)
    path: Path = sqlite_path(database_url)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None)
    try:
        apply_migrations(conn)
        totals = {"pages": 0, "fetched": 0, "rejected": 0, "outside_window": 0, "inserted": 0}
        # The provider is queried with no transaction open, so the write lock is held only while
        # one page is stored. The recorder can keep writing during a long backfill.
        async with aclosing(
            fetch_pages(endpoint, ssid, active_id, size, start_ts, end_ts)
        ) as pages:
            async for candles in pages:
                page = parse_history_candles(candles, active_id, size)
                rows = in_window(page.rows, start_ts)
                totals["pages"] += 1
                totals["fetched"] += len(candles)
                totals["rejected"] += page.rejected
                totals["outside_window"] += len(page.rows) - len(rows)
                totals["inserted"] += _store_page(conn, rows)
    finally:
        conn.close()
    return totals


def _store_page(conn: sqlite3.Connection, rows: list[tuple]) -> int:
    """Store one page in its own short write transaction. Pages already stored are kept."""
    if not rows:
        return 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        inserted = store_rows(conn, rows)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return inserted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill historical candles.")
    parser.add_argument("--active", type=int, default=1861)
    parser.add_argument("--size", type=int, default=60, help="candle size in seconds")
    parser.add_argument("--days", type=float, default=7.0)
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.iq_ssid is None:
        raise SystemExit("IQ_SSID is not set")
    if not settings.market_data_enabled:
        raise SystemExit("backfill needs MARKET_DATA_ENABLED=true")
    ssid = settings.iq_ssid.get_secret_value()
    register_secret(ssid)

    totals = asyncio.run(backfill(settings.database_url, settings.iq_ws_endpoint, ssid,
                                  args.active, args.size, args.days))
    log.info("backfill active=%s size=%ss days=%s: %s", args.active, args.size, args.days, totals)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
