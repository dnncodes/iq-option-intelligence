"""Shadow trades: every combined candidate that clears all gates except `combined_sample`.

A candidate is recorded for each expiry (3, 4 and 5 minutes) so the three horizons can be
compared on the same signals. Settlement uses the same labelling rule as every other outcome in
the platform (`app.evaluation.outcomes.label`), so the results are comparable.

This module is pure SQL and statistics. It must not import the dashboard: the dashboard reads
these counts for its `combined_sample` gate.
"""

from __future__ import annotations

# ruff: noqa: S608 - SQL table names come only from TABLES, a fixed whitelist; no user input is interpolated.
import sqlite3
from datetime import UTC, datetime

from app.evaluation.outcomes import Outcome, Signal, label
from app.evaluation.stats import wilson_interval
from app.market.candles import SecondBar

EXPIRIES: tuple[int, ...] = (180, 240, 300)
MIN_DECIDED = 200  # the combined_sample gate: decided shadow trades needed at one expiry

# Two ledgers that never share rows. "strict" feeds the combined_sample gate. "advisory" holds
# the Tier 2 candidates and is never counted toward that gate. The name is fixed here, so the
# SQL below never takes a table name from outside this module.
TABLES = {"strict": "shadow_trades", "advisory": "shadow_advisory"}


def breakeven(payout: float) -> float:
    """Win rate at which a binary trade with this payout (profit per unit stake) breaks even."""
    if not 0 < payout <= 1:
        raise ValueError("payout must be in (0, 1]")
    return 1 / (1 + payout)


def wilson_lower(wins: int, decided: int) -> float:
    """Lower 95% bound of the win rate. Zero when there is no decided trade."""
    if decided <= 0:
        return 0.0
    return wilson_interval(wins, decided)[0]


def record(conn: sqlite3.Connection, asset_id: int, direction: str, signal_second: int,
           groups_json: str, kind: str = "strict") -> int:
    """Store one candidate for every expiry. Re-recording the same candidate inserts nothing."""
    if direction not in ("BUY", "SELL"):
        raise ValueError("direction must be BUY or SELL")
    table = TABLES[kind]
    inserted = 0
    for expiry in EXPIRIES:
        cur = conn.execute(
            f"""INSERT OR IGNORE INTO {table}
               (asset_id, direction, expiry_s, signal_second, groups_json)
               VALUES (?, ?, ?, ?, ?)""",
            (asset_id, direction, expiry, signal_second, groups_json),
        )
        inserted += cur.rowcount
    return inserted


def _bars(conn: sqlite3.Connection, asset_id: int, start: int, end: int) -> dict[int, SecondBar]:
    rows = conn.execute(
        """SELECT second, open, high, low, close FROM second_bars
           WHERE instrument_id = ? AND second BETWEEN ? AND ?""",
        (asset_id, start, end),
    ).fetchall()
    return {int(r[0]): SecondBar(active_id=asset_id, second=int(r[0]), open=float(r[1]),
                                 high=float(r[2]), low=float(r[3]), close=float(r[4]),
                                 volume=None, phase=None) for r in rows}


def settle_due(conn: sqlite3.Connection, now: int, grace_seconds: int = 600,
               kind: str = "strict") -> int:
    """Settle every open candidate whose expiry has passed. Returns how many were settled.

    A missing exit bar waits for `grace_seconds` before the candidate is closed as UNRESOLVED,
    so a late bar is not lost. UNRESOLVED never counts as decided.
    """
    table = TABLES[kind]
    open_rows = conn.execute(
        f"""SELECT shadow_id, asset_id, direction, expiry_s, signal_second FROM {table}
           WHERE outcome IS NULL AND signal_second + 1 + expiry_s <= ?
           ORDER BY signal_second, shadow_id""",
        (now,),
    ).fetchall()
    settled = 0
    for shadow_id, asset_id, direction, expiry, signal_second in open_rows:
        exit_second = signal_second + 1 + expiry
        bars = _bars(conn, asset_id, signal_second + 1, exit_second)
        result = label(Signal(signal_second, direction), bars, expiry)
        if result.outcome is Outcome.UNRESOLVED and now < exit_second + grace_seconds:
            continue
        entry = bars.get(signal_second + 1)
        exit_bar = bars.get(exit_second)
        conn.execute(
            f"""UPDATE {table} SET outcome = ?, entry_price = ?, settle_price = ?,
               settle_second = ?, settled_at = ? WHERE shadow_id = ?""",
            (result.outcome.value, entry.open if entry else None,
             exit_bar.close if exit_bar else None, exit_second,
             datetime.fromtimestamp(now, tz=UTC).isoformat(), shadow_id),
        )
        settled += 1
    return settled


def decided_counts(conn: sqlite3.Connection, asset_id: int, expiry: int,
                   kind: str = "strict") -> tuple[int, int]:
    """(decided, wins) at one expiry. TIE and UNRESOLVED are not decided. Zero if no table."""
    table = TABLES[kind]
    try:
        row = conn.execute(
            f"""SELECT COUNT(*), COALESCE(SUM(outcome = 'WIN'), 0) FROM {table}
               WHERE asset_id = ? AND expiry_s = ? AND outcome IN ('WIN', 'LOSS')""",
            (asset_id, expiry),
        ).fetchone()
    except sqlite3.OperationalError:
        return 0, 0  # the migration has not run yet
    return int(row[0]), int(row[1])


def stats(conn: sqlite3.Connection, asset_id: int, payout: float,
          kind: str = "strict") -> dict[int, dict[str, float]]:
    """Per-expiry progress and results, with the breakeven win rate for the given payout."""
    out: dict[int, dict[str, float]] = {}
    for expiry in EXPIRIES:
        decided, wins = decided_counts(conn, asset_id, expiry, kind)
        try:
            pending = conn.execute(
                f"SELECT COUNT(*) FROM {TABLES[kind]} WHERE asset_id = ? AND expiry_s = ? "
                "AND outcome IS NULL", (asset_id, expiry)).fetchone()[0]
        except sqlite3.OperationalError:
            pending = 0  # the migration has not run yet
        out[expiry] = {
            "decided": decided,
            "wins": wins,
            "win_rate": (wins / decided) if decided else None,
            "win_rate_lower_95": wilson_lower(wins, decided),
            "breakeven": breakeven(payout),
            "pending": int(pending),
            "progress": min(decided, MIN_DECIDED) / MIN_DECIDED,
        }
    return out
