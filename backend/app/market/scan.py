"""Deep scan: does each catalogue symbol actually deliver candles right now?

For every symbol, a candle subscription is opened in batches over an authenticated
connection and frames are counted for a fixed window. Read-only: no orders, no
account actions. A symbol is LIVE when at least one candle frame arrives, SILENT when
none does, and ERROR when its batch could not be read. Results are never inferred:
a missing frame is recorded as SILENT, not filled.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from app.market.iq_adapter import open_authenticated

LIVE, SILENT, ERROR = "LIVE", "SILENT", "ERROR"


@dataclass(frozen=True)
class ScanResult:
    instrument_id: int
    frames: int
    status: str
    detail: str | None = None
    distinct_closes: int = 0


async def scan_batch(endpoint: str, ssid: str, active_ids: Sequence[int],
                     window_seconds: float) -> list[ScanResult]:
    try:
        ws = await open_authenticated(endpoint, ssid)
    except Exception as exc:  # any failure is recorded against the batch, never hidden
        return [ScanResult(i, 0, ERROR, type(exc).__name__) for i in active_ids]
    counts = {i: 0 for i in active_ids}
    closes: dict[int, set[float]] = {i: set() for i in active_ids}
    try:
        for active_id in active_ids:
            await ws.send(json.dumps({
                "name": "subscribeMessage",
                "msg": {"name": "candle-generated",
                        "params": {"routingFilters": {"active_id": active_id, "size": 1}}},
            }))
        deadline = time.monotonic() + window_seconds
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                raw = await asyncio.wait_for(ws.recv(), remaining)
            except TimeoutError:
                break
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(obj, dict) or obj.get("name") != "candle-generated":
                continue
            msg = obj.get("msg")
            if isinstance(msg, dict) and msg.get("size") == 1:
                active = msg.get("active_id")
                if active in counts:
                    counts[active] += 1
                    if isinstance(msg.get("close"), (int, float)):
                        closes[active].add(float(msg["close"]))
    except Exception as exc:
        return [ScanResult(i, counts[i], ERROR, type(exc).__name__, len(closes[i]))
                for i in active_ids]
    finally:
        await ws.close()
    return [
        ScanResult(i, counts[i], LIVE if counts[i] > 0 else SILENT, None, len(closes[i]))
        for i in active_ids
    ]


async def scan_all(endpoint: str, ssid: str, active_ids: Sequence[int],
                   window_seconds: float = 15.0, batch_size: int = 25) -> list[ScanResult]:
    if batch_size <= 0 or window_seconds <= 0:
        raise ValueError("batch_size and window_seconds must be positive")
    results: list[ScanResult] = []
    for start in range(0, len(active_ids), batch_size):
        batch = list(active_ids[start:start + batch_size])
        results.extend(await scan_batch(endpoint, ssid, batch, window_seconds))
    return results


def persist_scans(conn: sqlite3.Connection, results: Sequence[ScanResult], window_seconds: float,
                  now: datetime | None = None) -> int:
    stamp = (now or datetime.now(UTC)).isoformat()
    conn.execute("BEGIN")
    try:
        conn.executemany(
            """INSERT INTO candle_scans (instrument_id, scanned_at, window_seconds, frames,
                                         status, detail, distinct_closes)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [(r.instrument_id, stamp, int(window_seconds), r.frames, r.status, r.detail,
              r.distinct_closes) for r in results],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return len(results)
