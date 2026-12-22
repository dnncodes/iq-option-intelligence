"""Signal history for the history page, from the notifier's delivery log.

`telegram_deliveries` is the only table that records signals that were actually emitted together
with how they resolved: a SIGNAL row when a signal was posted and a RESULT row when its expiry
was labelled. A signal with no RESULT row yet is PENDING. Nothing here is estimated.

What the log does not hold is stake, payout and balance, because no paper account exists and
payouts are unverified. Those fields are therefore absent from the response, and `unavailable`
says so with the reason. The page shows "not available" for them, never a figure.

The headline win rate is reported only once enough trades are decided (the same floor the
dashboard uses for a probability). Below it the response still carries the counts and the Wilson
interval so a reader can see how little evidence there is, but `validated` is false.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.dashboard import MIN_DECIDED_FOR_PROBABILITY
from app.evaluation.stats import wilson_interval

MAX_LIMIT = 500

# One SIGNAL row joined to its RESULT row (same instrument, strategy, second, expiry, direction).
_LOGGED = """
WITH logged AS (
  SELECT d.delivery_key, d.instrument_id, d.strategy_id, d.signal_second, d.expiry_seconds,
         d.direction,
         (SELECT r.outcome FROM telegram_deliveries r
           WHERE r.kind = 'RESULT' AND r.instrument_id = d.instrument_id
             AND r.strategy_id = d.strategy_id AND r.signal_second = d.signal_second
             AND r.expiry_seconds = d.expiry_seconds AND r.direction = d.direction
           LIMIT 1) AS outcome
  FROM telegram_deliveries d
  WHERE d.kind = 'SIGNAL'
)
"""

UNAVAILABLE = {
    "paper_pnl": "Shown from the paper account once one exists (see the paper section).",
    "profit_factor": "Needs stake and payout per trade, which are not recorded.",
    "max_drawdown": "Needs a balance history, which is not recorded.",
    "paper_balance": "Starts with the first settled paper trade (see the paper section).",
}


def summarise_counts(wins: int, losses: int, ties: int, unresolved: int, pending: int
                     ) -> dict[str, Any]:
    """Counts plus the win rate on decided trades (ties and unresolved are excluded)."""
    decided = wins + losses
    interval = wilson_interval(wins, decided) if decided > 0 else None
    return {
        "signals": wins + losses + ties + unresolved + pending,
        "wins": wins, "losses": losses, "ties": ties, "unresolved": unresolved,
        "pending": pending, "decided": decided,
        "win_rate": wins / decided if decided else None,
        "interval": list(interval) if interval else None,
        "min_decided": MIN_DECIDED_FOR_PROBABILITY,
        "validated": decided >= MIN_DECIDED_FOR_PROBABILITY,
    }


# S608: both statements concatenate only module constants; limit and offset are bound.
_COUNTS_SQL = _LOGGED + """SELECT COUNT(*), COALESCE(SUM(outcome = 'WIN'), 0),
                          COALESCE(SUM(outcome = 'LOSS'), 0), COALESCE(SUM(outcome = 'TIE'), 0),
                          COALESCE(SUM(outcome = 'UNRESOLVED'), 0),
                          COALESCE(SUM(outcome IS NULL), 0)
                   FROM logged"""  # noqa: S608
_ROWS_SQL = _LOGGED + """SELECT l.delivery_key, l.instrument_id, i.canonical_symbol, l.strategy_id,
                        l.signal_second, l.expiry_seconds, l.direction, l.outcome
                 FROM logged l LEFT JOIN instruments i ON i.instrument_id = l.instrument_id
                 ORDER BY l.signal_second DESC, l.delivery_key LIMIT ? OFFSET ?"""  # noqa: S608


def read_history(conn: sqlite3.Connection, limit: int = 100, offset: int = 0
                 ) -> dict[str, Any]:
    limit = max(1, min(limit, MAX_LIMIT))
    offset = max(0, offset)
    counts = conn.execute(_COUNTS_SQL).fetchone()
    summary = summarise_counts(int(counts[1]), int(counts[2]), int(counts[3]), int(counts[4]),
                               int(counts[5]))
    rows = conn.execute(_ROWS_SQL, (limit, offset)).fetchall()
    entries = [{
        "key": r[0], "instrument_id": int(r[1]),
        "symbol": r[2] if r[2] is not None else str(r[1]),
        "strategy_id": r[3],
        "time": datetime.fromtimestamp(int(r[4]), tz=UTC).isoformat(),
        "expiry_seconds": int(r[5]), "direction": r[6],
        "outcome": r[7] if r[7] is not None else "PENDING",
    } for r in rows]
    return {
        "source": "telegram_deliveries",
        "summary": summary,
        "entries": entries,
        "total": summary["signals"],
        "limit": limit,
        "offset": offset,
        "unavailable": UNAVAILABLE,
    }
