"""Backfill one-minute history for every catalogue symbol that delivered candle frames in a scan.

    python -m app.market.backfill_all --days 7 --size 60 --report ../docs/audit/backfill.json

Symbols are taken from the latest candle scan (`candle_scans`) where frames > 0. Each symbol is
fetched with the verified single-symbol backfill, one at a time, with a pause between symbols.
A failure on one symbol is recorded by exception class name and the run continues. Stored rows
are idempotent, so the run can be repeated safely. Only counts and names are written; no
credential, account or message content is printed or saved.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.config import get_settings, sqlite_path
from app.logging_setup import configure_logging, register_secret
from app.market.backfill import backfill

PAUSE_SECONDS = 0.5


def scanned_symbols(conn: sqlite3.Connection) -> list[tuple[int, str]]:
    """(instrument_id, catalogue_name) for every symbol with frames in the latest scan."""
    rows = conn.execute(
        """SELECT s.instrument_id, d.catalogue_name
           FROM candle_scans s JOIN catalogue_detail d ON d.instrument_id = s.instrument_id
           WHERE s.scanned_at = (SELECT MAX(scanned_at) FROM candle_scans) AND s.frames > 0
           ORDER BY s.instrument_id"""
    ).fetchall()
    return [(int(i), str(n)) for i, n in rows]


async def run(days: float, size: int, report: Path | None,
              only: set[int] | None = None) -> dict[str, object]:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.iq_ssid is None:
        raise SystemExit("IQ_SSID is not set")
    if not settings.market_data_enabled:
        raise SystemExit("backfill needs MARKET_DATA_ENABLED=true")
    ssid = settings.iq_ssid.get_secret_value()
    register_secret(ssid)

    path = sqlite_path(settings.database_url)
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        symbols = scanned_symbols(conn)
    finally:
        conn.close()

    if only is not None:
        symbols = [(i, n) for i, n in symbols if i in only]
    results: list[dict[str, object]] = []
    for instrument_id, name in symbols:
        try:
            totals = await backfill(settings.database_url, settings.iq_ws_endpoint, ssid,
                                    instrument_id, size, days)
            results.append({"instrument_id": instrument_id, "name": name, "status": "OK", **totals})
        except Exception as exc:  # recorded per symbol; the run continues
            results.append({"instrument_id": instrument_id, "name": name, "status": "ERROR",
                            "error": type(exc).__name__})
        await asyncio.sleep(PAUSE_SECONDS)

    summary: dict[str, object] = {
        "run_at": datetime.now(UTC).isoformat(),
        "days": days,
        "size_seconds": size,
        "symbols": len(symbols),
        "ok": sum(1 for r in results if r["status"] == "OK"),
        "error": sum(1 for r in results if r["status"] == "ERROR"),
        "results": results,
    }
    if report is not None:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill history for every scanned symbol.")
    parser.add_argument("--days", type=float, default=7.0)
    parser.add_argument("--size", type=int, default=60, help="candle size in seconds")
    parser.add_argument("--report", type=Path, default=None, help="write a JSON report here")
    parser.add_argument("--ids", default="", help="comma-separated instrument ids to fetch only")
    args = parser.parse_args(argv)
    only = {int(x) for x in args.ids.split(",") if x.strip()} or None
    summary = asyncio.run(run(args.days, args.size, args.report, only))
    print({k: v for k, v in summary.items() if k != "results"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
