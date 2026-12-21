"""Integrity report for the stored one-minute candles.

    python -m app.market.integrity --days 7 --report ../docs/audit/integrity.json

Read-only. For every instrument it counts rows, the span, timestamps that are not on a minute
boundary, candles whose high/low do not bracket open and close, non-positive or missing prices,
and gaps (a step of more than one minute between neighbouring candles). Gaps are reported, not
filled: markets close, and a filled gap would invent prices. Only counts and ids are written.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path

from app.config import get_settings, sqlite_path

MINUTE = 60

_PER_ASSET_SQL = """
WITH w AS (
  SELECT instrument_id, from_ts, open, high, low, close,
         LAG(from_ts) OVER (PARTITION BY instrument_id ORDER BY from_ts) AS prev
  FROM candles_history WHERE size = 60 AND from_ts >= :since
)
SELECT instrument_id, COUNT(*), MIN(from_ts), MAX(from_ts),
  SUM(from_ts % 60 != 0),
  SUM(high < low OR high < open OR high < close OR low > open OR low > close),
  SUM(open IS NULL OR high IS NULL OR low IS NULL OR close IS NULL
      OR open <= 0 OR high <= 0 OR low <= 0 OR close <= 0),
  SUM(prev IS NOT NULL AND from_ts - prev > 60),
  COALESCE(MAX(from_ts - prev), 0)
FROM w GROUP BY instrument_id ORDER BY instrument_id
"""  # noqa: S608 - fixed text, the only parameter is bound


def check(conn: sqlite3.Connection, window_days: float = 7.0, now: int | None = None) -> dict:
    """Integrity of the last `window_days` of one-minute candles, per instrument and overall."""
    now = int(time.time()) if now is None else now
    since = now - int(window_days * 86400)
    assets: list[dict] = []
    for (iid, rows, first, last, misaligned, bad_ohlc, bad_price, gaps, max_gap) in conn.execute(
        _PER_ASSET_SQL, {"since": since}
    ):
        span = int(last) - int(first)
        expected = span // MINUTE + 1
        assets.append({
            "instrument_id": int(iid), "rows": int(rows), "first": int(first), "last": int(last),
            "span_days": round(span / 86400, 2),
            "coverage": round(int(rows) / expected, 4),
            "misaligned": int(misaligned), "bad_ohlc": int(bad_ohlc),
            "bad_price": int(bad_price), "gaps": int(gaps),
            "max_gap_minutes": int(max_gap) // MINUTE,
            "covers_window": int(first) <= since + 86400,
            "reaches_now": int(last) >= now - 86400,
        })
    coverages = sorted(a["coverage"] for a in assets)
    median = coverages[len(coverages) // 2] if coverages else None
    defects = [a for a in assets if a["misaligned"] or a["bad_ohlc"] or a["bad_price"]]
    return {
        "window_days": window_days,
        "generated_at": now,
        "assets": len(assets),
        "rows": sum(a["rows"] for a in assets),
        "assets_with_defects": len(defects),
        "defects": [a["instrument_id"] for a in defects],
        "assets_covering_window": sum(a["covers_window"] for a in assets),
        "assets_reaching_now": sum(a["reaches_now"] for a in assets),
        "assets_with_gaps": sum(1 for a in assets if a["gaps"]),
        "median_coverage": median,
        "per_asset": assets,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Integrity report for stored candles.")
    parser.add_argument("--days", type=float, default=7.0)
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)
    path = sqlite_path(get_settings().database_url)
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        result = check(conn, args.days)
    finally:
        conn.close()
    summary = {k: v for k, v in result.items() if k != "per_asset"}
    print(json.dumps(summary, indent=2))
    if args.report:
        args.report.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 1 if result["assets_with_defects"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
