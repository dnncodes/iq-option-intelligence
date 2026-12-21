"""Storage for one-second bars: idempotent writes, range reads, and a persistence loop.

Writes use an upsert keyed by (instrument_id, second), so a repeated frame for
the same second replaces the earlier one and a restart never duplicates rows.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from collections.abc import Sequence

from app.market.candles import SecondBar
from app.storage.migrations import apply_migrations

log = logging.getLogger(__name__)

MAX_BUFFERED_BARS = 20_000  # about five and a half hours of one bar a second
RETRY_SECONDS = 2.0

_UPSERT = """
INSERT INTO second_bars (instrument_id, second, open, high, low, close, volume, phase)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (instrument_id, second) DO UPDATE SET
    open = excluded.open,
    high = excluded.high,
    low = excluded.low,
    close = excluded.close,
    volume = excluded.volume,
    phase = excluded.phase,
    received_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
"""


class SecondBarRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection
        apply_migrations(connection)

    def upsert_many(self, bars: Sequence[SecondBar]) -> int:
        if not bars:
            return 0
        rows = [
            (b.active_id, b.second, b.open, b.high, b.low, b.close, b.volume, b.phase)
            for b in bars
        ]
        self._conn.execute("BEGIN")
        try:
            self._conn.executemany(_UPSERT, rows)
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return len(rows)

    def count(self, active_id: int) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM second_bars WHERE instrument_id = ?", (active_id,)
        ).fetchone()
        return int(row[0])

    def bars(self, active_id: int, start: int, end: int) -> list[SecondBar]:
        """Bars with start <= second < end, oldest first."""
        rows = self._conn.execute(
            """
            SELECT instrument_id, second, open, high, low, close, volume, phase
            FROM second_bars
            WHERE instrument_id = ? AND second >= ? AND second < ?
            ORDER BY second
            """,
            (active_id, start, end),
        ).fetchall()
        return [
            SecondBar(
                active_id=r[0], second=r[1], open=r[2], high=r[3], low=r[4],
                close=r[5], volume=r[6], phase=r[7],
            )
            for r in rows
        ]


async def persist_bars(
    adapter,
    repo: SecondBarRepository,
    stop: asyncio.Event,
    *,
    batch_size: int = 200,
    flush_seconds: float = 1.0,
) -> int:
    """Drain the adapter queue into storage until `stop` is set. Returns rows written."""
    written = 0
    buffer: list[SecondBar] = []
    last_flush = time.monotonic()
    retry_at = 0.0

    def flush() -> None:
        nonlocal written, buffer, last_flush, retry_at
        last_flush = time.monotonic()
        if not buffer or last_flush < retry_at:
            return
        try:
            written += repo.upsert_many(buffer)
            buffer = []
        except sqlite3.Error:
            # A lock held by another process must never end the writer: keep the bars and
            # retry on the next pass. The buffer is capped so a long outage cannot exhaust
            # memory; the oldest bars are dropped first and counted in the log.
            retry_at = time.monotonic() + RETRY_SECONDS
            log.warning("could not store %d bars, will retry", len(buffer), exc_info=True)
            if len(buffer) > MAX_BUFFERED_BARS:
                log.error("dropping %d oldest unstored bars", len(buffer) - MAX_BUFFERED_BARS)
                buffer = buffer[-MAX_BUFFERED_BARS:]

    while not stop.is_set():
        try:
            bar = await asyncio.wait_for(adapter.queue.get(), 0.5)
        except TimeoutError:
            bar = None
        if bar is not None:
            buffer.append(bar)
        if buffer and (len(buffer) >= batch_size or time.monotonic() - last_flush >= flush_seconds):
            flush()

    while not adapter.queue.empty():
        buffer.append(adapter.queue.get_nowait())
    flush()
    return written
