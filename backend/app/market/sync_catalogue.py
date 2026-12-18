"""Sync the IQ Option catalogue into the platform database, and optionally deep-scan it.

    python -m app.market.sync_catalogue                 # catalogue only
    python -m app.market.sync_catalogue --scan          # catalogue + candle scan (live)

The scan needs MARKET_DATA_ENABLED=true and opens read-only candle subscriptions.
Only counts are printed; no credential or profile content is ever printed.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sqlite3
from collections import Counter
from pathlib import Path

from app.config import get_settings
from app.logging_setup import configure_logging, register_secret
from app.market.catalogue_sync import persist, rows_from
from app.market.iq_adapter import fetch_catalogue
from app.market.scan import LIVE, persist_scans, scan_all
from app.storage.bars import SecondBarRepository

log = logging.getLogger(__name__)


def _db_path(database_url: str) -> Path:
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise ValueError("only sqlite:/// URLs are supported")
    path = Path(database_url[len(prefix):])
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


async def sync(scan: bool, window: float, batch: int) -> dict[str, object]:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.iq_ssid is None:
        raise RuntimeError("IQ_SSID is not set")
    ssid = settings.iq_ssid.get_secret_value()
    register_secret(ssid)
    if scan and not settings.market_data_enabled:
        raise RuntimeError("scanning needs MARKET_DATA_ENABLED=true")

    entries = await fetch_catalogue(settings.iq_ws_endpoint, ssid)
    conn = sqlite3.connect(str(_db_path(settings.database_url)), isolation_level=None)
    try:
        SecondBarRepository(conn)  # applies pending migrations
        rows = rows_from(entries)
        stored = persist(conn, rows)
        summary: dict[str, object] = {
            "catalogue_entries": len(entries),
            "stored": stored,
            "enabled": sum(1 for r in rows if r.enabled),
            "suspended": sum(1 for r in rows if r.is_suspended),
            "sections": dict(Counter(r.section for r in rows)),
        }
        if scan:
            results = await scan_all(
                settings.iq_ws_endpoint, ssid, [r.instrument_id for r in rows],
                window_seconds=window, batch_size=batch,
            )
            persist_scans(conn, results, window)
            by_status = Counter(r.status for r in results)
            summary["scan"] = dict(by_status)
            summary["live_by_section"] = dict(Counter(
                r.section for r, s in zip(rows, results, strict=True) if s.status == LIVE))
        return summary
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync the IQ Option catalogue.")
    parser.add_argument("--scan", action="store_true", help="also deep-scan candle availability")
    parser.add_argument("--window", type=float, default=15.0, help="seconds to listen per batch")
    parser.add_argument("--batch", type=int, default=25, help="symbols per connection")
    args = parser.parse_args()
    summary = asyncio.run(sync(args.scan, args.window, args.batch))
    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
