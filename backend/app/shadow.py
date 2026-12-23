"""Shadow validator: record combined candidates and settle them, for every configured asset.

    python -m app.shadow --poll 30

It never posts anything. Each pass reads the same dashboard payload the API and Telegram use, so a
candidate here is exactly a signal the dashboard would show if the sample gate were open.
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import time
from typing import Any

from app import shadow_store
from app.config import get_settings, parse_asset_ids, sqlite_path
from app.dashboard import build_dashboard
from app.logging_setup import configure_logging
from app.storage.bars import SecondBarRepository

log = logging.getLogger(__name__)

# The one gate shadow trades exist to accumulate. Every other gate must pass for a candidate.
GATE_EXEMPT = frozenset({"combined_sample"})


def observe(conn: sqlite3.Connection, payload: dict[str, Any]) -> int:
    """Record the payload's consensus candidate if the feed is live and every other gate passes.

    Returns how many expiry rows were newly inserted (zero for a duplicate or a non-candidate).
    """
    if payload["feed"]["state"] != "LIVE":
        return 0
    consensus = payload["consensus"]
    direction = consensus["direction"]
    minute_end = payload["final_signal"].get("minute_end")
    if direction not in ("BUY", "SELL") or minute_end is None:
        return 0
    failing = {g["name"] for g in payload["final_signal"]["gates"] if not g["passed"]}
    if not failing <= GATE_EXEMPT:
        return 0
    snapshot = {k: consensus[k] for k in ("buy", "sell", "neutral", "total_groups", "threshold")}
    snapshot["groups"] = consensus["groups"]
    return shadow_store.record(conn, payload["asset"]["active_id"], direction,
                               int(minute_end) - 1, json.dumps(snapshot, sort_keys=True))


def run_pass(conn: sqlite3.Connection, asset_ids: list[int], threshold: int, now: int) -> dict:
    """One pass over every asset, then settlement of whatever has expired."""
    recorded = 0
    for asset_id in asset_ids:
        payload = build_dashboard(conn, asset_id, "M1", "3m", now, threshold)
        recorded += observe(conn, payload)
    settled = sum(shadow_store.settle_due(conn, now, kind=kind)
                  for kind in shadow_store.TABLES)
    return {"recorded": recorded, "settled": settled}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.shadow")
    parser.add_argument("--poll", type=float, default=30.0, help="seconds between passes")
    parser.add_argument("--once", action="store_true", help="one pass, then exit")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)
    ids = parse_asset_ids(settings.assets)
    conn = sqlite3.connect(str(sqlite_path(settings.database_url)), isolation_level=None,
                           timeout=30)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        SecondBarRepository(conn)  # applies pending migrations, including shadow_trades
        while True:
            try:
                result = run_pass(conn, ids, settings.min_strategy_convergence, int(time.time()))
                log.info("shadow pass assets=%s recorded=%d settled=%d",
                         ids, result["recorded"], result["settled"])
            except sqlite3.Error as exc:
                log.warning("database busy or unavailable (%s); retrying", type(exc).__name__)
            if args.once:
                return 0
            time.sleep(args.poll)
    except KeyboardInterrupt:
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
