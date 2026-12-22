"""Read-only paper-account report for the History page. Never writes, never calls the provider."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.paper.ledger import Totals, summarise

RECENT_LIMIT = 50


def _totals(conn: sqlite3.Connection, account_id: int, pass_mark: int | None) -> Totals:
    """Totals for the account. pass_mark None means all trades, 1 or 0 filters by the flag."""
    row = conn.execute(
        """SELECT
              COALESCE(SUM(status = 'OPEN'), 0),
              COALESCE(SUM(outcome = 'WIN'), 0),
              COALESCE(SUM(outcome = 'LOSS'), 0),
              COALESCE(SUM(outcome = 'TIE'), 0),
              COALESCE(SUM(outcome = 'UNRESOLVED'), 0),
              COALESCE(SUM(pnl), 0)
            FROM paper_trades
            WHERE account_id = ? AND (? IS NULL OR passes_pass_mark = ?)""",
        (account_id, pass_mark, pass_mark)).fetchone()
    return Totals(int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]), float(row[5]))


def paper_report(conn: sqlite3.Connection) -> dict[str, Any]:
    account = conn.execute(
        "SELECT account_id, name, starting_balance, payout FROM paper_accounts "
        "ORDER BY account_id LIMIT 1").fetchone()
    if account is None:
        return {"available": False,
                "reason": "No paper account yet. Start the paper trader to create it."}
    account_id, name, starting, payout = account
    overall = _totals(conn, account_id, None)
    pass_mark = _totals(conn, account_id, 1)
    not_pass = _totals(conn, account_id, 0)
    recent = conn.execute(
        """SELECT family, instrument_id, direction, expiry_minutes, passes_pass_mark, proposed,
                  stake, entry_price, exit_price, status, outcome, pnl, opened_at, settled_at
           FROM paper_trades WHERE account_id = ? ORDER BY trade_id DESC LIMIT ?""",
        (account_id, RECENT_LIMIT)).fetchall()
    keys = ("family", "instrument_id", "direction", "expiry_minutes", "passes_pass_mark",
            "proposed", "stake", "entry_price", "exit_price", "status", "outcome", "pnl",
            "opened_at", "settled_at")
    trades = [dict(zip(keys, r, strict=True)) for r in recent]
    for t in trades:
        t["passes_pass_mark"] = bool(t["passes_pass_mark"])
        t["proposed"] = bool(t["proposed"])
    return {
        "available": True,
        "account": {
            "name": name,
            "currency": "PAPER",
            "starting_balance": starting,
            "balance": round(starting + overall.pnl, 2),
            "payout_assumed": payout,
            "payout_note": "Assumed, not a verified broker payout.",
        },
        "overall": summarise(overall),
        "pass_mark": summarise(pass_mark),
        "not_pass_mark": summarise(not_pass),
        "trades": trades,
        "note": "Simulated trades on the emitter's signal. No order is placed anywhere.",
    }
