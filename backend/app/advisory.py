"""Signal selection and the 15-minute cadence.

Two tiers, never mixed:
- VALIDATED: the dashboard's final signal, with every gate passed. Posted at once.
- ADVISORY (Best Available | Unvalidated): when no signal has been emitted for CADENCE_SECONDS
  on a LIVE feed, the single best candidate is emitted. It has failed at least one gate, so
  its accuracy is unknown. It is recorded only in `shadow_advisory`.

Honest limits: when no strategy has a direction, there is nothing to report, and no advisory is
emitted. The timer keeps running. A direction is never invented.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

CADENCE_SECONDS = 14 * 60  # 14 minutes: a 60 s buffer inside the 15-minute window
STREAM = "combined"
# Must equal app.dashboard.STATUS_AVAILABLE. Not imported: the dashboard imports this module.
STATUS_AVAILABLE = "AVAILABLE"
VALIDATED = "VALIDATED"
ADVISORY = "ADVISORY"
MODES = ("off", "validated_only", "guaranteed_15m")

# Gate names as the message shows them.
GATE_LABEL = {
    "feed_live": "feed", "coverage": "coverage", "consensus": "consensus",
    "no_strong_veto": "veto", "combined_sample": "sample",
}


@dataclass(frozen=True)
class Candidate:
    tier: str
    direction: str
    signal_second: int
    agreeing_groups: int
    opposing_groups: int
    total_groups: int
    active_strategies: int
    missing_gates: tuple[str, ...]
    tie_break: str | None  # "strategy_bias" when the group vote was level

    @property
    def low_conviction(self) -> bool:
        # Every advisory is unvalidated, so it is always low conviction. No threshold is invented.
        return self.tier == ADVISORY


def _gate_names(payload: dict[str, Any]) -> tuple[str, ...]:
    return tuple(GATE_LABEL[g["name"]] for g in payload["final_signal"]["gates"]
                 if not g["passed"])


def validated_candidate(payload: dict[str, Any]) -> Candidate | None:
    """Tier 1: only when the dashboard's own final signal is a direction with no failed gate."""
    fs = payload["final_signal"]
    if payload["feed"]["state"] != "LIVE" or fs["failed_gate"] is not None:
        return None
    if fs["direction"] not in ("BUY", "SELL") or fs.get("minute_end") is None:
        return None
    c = payload["consensus"]
    agreeing = c["buy"] if fs["direction"] == "BUY" else c["sell"]
    opposing = c["sell"] if fs["direction"] == "BUY" else c["buy"]
    return Candidate(VALIDATED, fs["direction"], int(fs["minute_end"]) - 1, agreeing, opposing,
                     c["total_groups"], c["available"], (), None)


def _strategy_bias(payload: dict[str, Any]) -> tuple[int, int]:
    available = [s for s in payload["strategies"] if s["status"] == STATUS_AVAILABLE]
    return (sum(1 for s in available if s["direction"] == "BUY"),
            sum(1 for s in available if s["direction"] == "SELL"))


def advisory_candidate(payload: dict[str, Any]) -> Candidate | None:
    """Tier 2 candidate for one asset, or None when there is no directional evidence."""
    if payload["feed"]["state"] != "LIVE":
        return None
    fs = payload["final_signal"]
    minute_end = fs.get("minute_end")
    if minute_end is None:
        return None
    c = payload["consensus"]
    buy, sell = c["buy"], c["sell"]
    tie_break = None
    if buy != sell:
        direction = "BUY" if buy > sell else "SELL"
    else:
        s_buy, s_sell = _strategy_bias(payload)
        if s_buy == s_sell:
            return None  # level on every measure: nothing honest to report
        direction = "BUY" if s_buy > s_sell else "SELL"
        tie_break = "strategy_bias"
    agreeing = buy if direction == "BUY" else sell
    opposing = sell if direction == "BUY" else buy
    return Candidate(ADVISORY, direction, int(minute_end) - 1, agreeing, opposing,
                     c["total_groups"], c["available"], _gate_names(payload), tie_break)


def rank(candidates: list[Candidate]) -> list[Candidate]:
    """Deterministic order: most agreeing groups, fewest opposing, most active strategies,
    and no tie-break needed before a vote-based pick."""
    return sorted(candidates, key=lambda c: (-c.agreeing_groups, c.opposing_groups,
                                             -c.active_strategies, c.tie_break is not None,
                                             c.direction))


def best_available(payloads: list[dict[str, Any]]) -> Candidate | None:
    found = [c for p in payloads if (c := advisory_candidate(p)) is not None]
    ranked = rank(found)
    return ranked[0] if ranked else None


def advisory_due(payload: dict[str, Any], last_emitted: int | None, now: int) -> Candidate | None:
    """Tier 2 is due when the timer has run for CADENCE_SECONDS. A missing timer means it has
    not started yet, so nothing is due."""
    if last_emitted is None or now - last_emitted < CADENCE_SECONDS:
        return None
    return best_available([payload])


def utc(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


class CadenceStore:
    """The last emission time for the combined stream. With no connection (dry run), memory only."""

    def __init__(self, conn: sqlite3.Connection | None, stream: str = STREAM) -> None:
        self._conn = conn
        self._stream = stream
        self._memory: tuple[int, str] | None = None

    def last(self) -> tuple[int, str] | None:
        if self._conn is None:
            return self._memory
        try:
            row = self._conn.execute(
                "SELECT last_emitted_at, last_tier FROM signal_cadence WHERE stream = ?",
                (self._stream,)).fetchone()
        except sqlite3.OperationalError:
            return None  # migration not applied yet
        return None if row is None else (int(row[0]), str(row[1]))

    def mark(self, now: int, tier: str) -> None:
        if self._conn is None:
            self._memory = (now, tier)
            return
        self._conn.execute(
            """INSERT INTO signal_cadence (stream, last_emitted_at, last_tier)
               VALUES (?, ?, ?)
               ON CONFLICT(stream) DO UPDATE SET last_emitted_at = excluded.last_emitted_at,
               last_tier = excluded.last_tier,
               updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')""",
            (self._stream, now, tier))


def cadence_block(conn: sqlite3.Connection | None, now: int) -> dict[str, Any]:
    """Read-only view for the dashboard: when the last emission was and when the next is due."""
    last = CadenceStore(conn).last() if conn is not None else None
    if last is None:
        return {"cadence_seconds": CADENCE_SECONDS, "last_emitted_at": None, "last_tier": None,
                "next_due_at": None, "seconds_until_due": None}
    at, tier = last
    due = at + CADENCE_SECONDS
    return {"cadence_seconds": CADENCE_SECONDS, "last_emitted_at": utc(at), "last_tier": tier,
            "next_due_at": utc(due), "seconds_until_due": max(0, due - now)}
