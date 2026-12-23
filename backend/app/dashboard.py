"""Dashboard data, computed only from stored evidence.

Every value is either produced by the platform or carries an explicit state:
- a strategy is AVAILABLE, INSUFFICIENT_DATA (with the reason) or NOT_IMPLEMENTED;
- the overall direction exists only when enough strategies agree (MIN_STRATEGY_CONVERGENCE);
- probability is null until a validated history exists for the signal it describes.

The API reads the database read-only. The recorder process is the only writer of bars.
"""

from __future__ import annotations

import sqlite3
import threading
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from app import shadow_store
from app.advisory import cadence_block
from app.config import get_settings, sqlite_path
from app.contracts.models import TIMEFRAME_SECONDS, Candle, Direction, StrategyResult
from app.evaluation.defaults import QUALITY
from app.evaluation.replay import history_summary
from app.evaluation.stats import Summary
from app.market.candles import SecondBar, SecondBarStore, aggregate
from app.strategies.fibo_levels import ANCHOR_SPAN_SECONDS, fibo_view
from app.strategies.live import LIVE_MODULES, last_minute_direction
from app.strategies.strategy_1 import Strategy1Template

STRATEGY_IDS = tuple(f"strategy_{i}" for i in range(1, 8))
STRATEGY_NAMES = {
    "strategy_1": "Moving-average crossover (EvertonScript)",
    "strategy_2": "FIBO REI DAS BINARIAS (HTF Fibonacci levels)",
    "strategy_3": "King",
    "strategy_4": "Setup CIRCULO Pro",
    "strategy_5": "Trader Price 2024",
    "strategy_6": "IQSignal",
    "strategy_7": "Double Engulfing",
}
FEED_STALE_SECONDS = 60
MIN_DECIDED_FOR_PROBABILITY = QUALITY.min_decided
# Candles a Strategy 1 decision needs: slow average plus signal smoothing, plus margin.
STRATEGY_1_WINDOW = 34 + 5 + 2

STATUS_AVAILABLE = "AVAILABLE"
STATUS_INSUFFICIENT = "INSUFFICIENT_DATA"
STATUS_NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


def expiration_seconds(expiration: str) -> int:
    if not expiration.endswith("m") or not expiration[:-1].isdigit():
        raise ValueError(f"unsupported expiration {expiration!r}")
    return int(expiration[:-1]) * 60


class DatabaseMissingError(RuntimeError):
    """The configured database file does not exist; the API reports 503, never empty data."""


def open_readonly(database_url: str) -> sqlite3.Connection:
    """Read-only connection. Never creates the file: a missing database is an error."""
    path = sqlite_path(database_url)
    if not path.is_file():
        raise DatabaseMissingError("database file not found; the recorder has not run yet")
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)


def _bars_since(conn: sqlite3.Connection, active_id: int, start: int) -> list[SecondBar]:
    rows = conn.execute(
        """SELECT instrument_id, second, open, high, low, close, volume, phase
           FROM second_bars WHERE instrument_id = ? AND second >= ? ORDER BY second""",
        (active_id, start),
    ).fetchall()
    return [SecondBar(active_id=r[0], second=r[1], open=r[2], high=r[3], low=r[4],
                      close=r[5], volume=r[6], phase=r[7]) for r in rows]


# Replaying the full history is the costly step; it is recomputed only when new bars arrive.
# Key: (database file, asset, expiry seconds). Value: (last stored second, summary).
_HISTORY_LOCK = threading.Lock()
_history_cache: dict[tuple[str, int, int], tuple[int | None, Summary]] = {}


def cached_history_summary(conn: sqlite3.Connection, active_id: int,
                           expiry_seconds: int) -> Summary:
    last = _last_second(conn, active_id)
    db_file = str(conn.execute("PRAGMA database_list").fetchone()[2])
    key = (db_file, active_id, expiry_seconds)
    with _HISTORY_LOCK:
        hit = _history_cache.get(key)
    if hit is not None and hit[0] == last:
        return hit[1]
    summary = history_summary(conn, active_id, expiry_seconds)
    with _HISTORY_LOCK:
        _history_cache[key] = (last, summary)
    return summary


def _last_second(conn: sqlite3.Connection, active_id: int) -> int | None:
    row = conn.execute(
        "SELECT MAX(second) FROM second_bars WHERE instrument_id = ?", (active_id,)
    ).fetchone()
    return None if row is None or row[0] is None else int(row[0])


def feed_status(conn: sqlite3.Connection | None, active_id: int, now_epoch: int) -> dict[str, Any]:
    last = _last_second(conn, active_id) if conn is not None else None
    if last is None:
        return {"state": "NO_DATA", "last_bar_at": None, "age_seconds": None,
                "stale_after_seconds": FEED_STALE_SECONDS, "clock_skew_seconds": 0}
    age = max(0, now_epoch - last)
    state = "LIVE" if age <= FEED_STALE_SECONDS else "STALE"
    # A bar stamped in the future means this machine's clock is behind the feed. Ages and
    # expiry times are computed from this clock, so the size of the lag is reported.
    skew = max(0, last - now_epoch)
    return {"state": state, "last_bar_at": _iso(last), "age_seconds": age,
            "stale_after_seconds": FEED_STALE_SECONDS, "clock_skew_seconds": skew}


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).isoformat()


def evaluate_strategy_1(conn: sqlite3.Connection, active_id: int,
                        timeframe: str) -> StrategyResult | None:
    """Strategy 1 on the latest closed candle of stored bars. None when nothing is stored.

    Shared by the dashboard and the Telegram notifier, so both always agree.
    """
    last = _last_second(conn, active_id)
    if last is None:
        return None
    span = TIMEFRAME_SECONDS[timeframe]
    bars = _bars_since(conn, active_id, last - STRATEGY_1_WINDOW * span - span)
    store = SecondBarStore(max_seconds=max(len(bars) + 10, 60))
    for b in bars:
        store.add(b)
    candles: list[Candle] = aggregate(store, active_id, timeframe, last + 1)
    template = Strategy1Template(lambda _i, _tf: candles)
    return template.evaluate(active_id, timeframe, datetime.fromtimestamp(last, tz=UTC))


# Strategies that read the same price pattern. Telemetry shows the group; the consensus counts
# each strategy once (see the module note on correlated votes).
# Five independent groups. Strategy 2 is a structural Fibonacci-level factor, not an average, so it
# does not share a group with the moving-average crossover of strategy 1.
STRATEGY_GROUP = {"strategy_1": "ma_cross", "strategy_2": "fibo_levels", "strategy_3": "king",
                  "strategy_4": "engulfing", "strategy_5": "td_count", "strategy_6": "engulfing",
                  "strategy_7": "engulfing"}
# Nothing is proposed now: strategy 2 is the FIBO specification the owner supplied.
PROPOSED: frozenset[str] = frozenset()
MAX_OPPOSING_GROUPS = 1  # two or more groups on the other side veto a consensus
# Gate names, in the order they are checked. The first failing gate is reported.
GATES = ("feed_live", "coverage", "consensus", "no_strong_veto", "combined_sample")
# Equal weights until a validated weighting exists. Recorded in every response.
EQUAL_WEIGHT = 1.0
MIN_COVERAGE = 6  # of 7 strategies must be available before any consensus is reported
SCORE = {"BUY": 1, "SELL": -1, "NEUTRAL": 0}


def _telemetry(strategy_id: str, direction: str | None) -> dict[str, Any]:
    """Raw score, weight and group for one strategy. Score is None when no direction exists."""
    return {"group": STRATEGY_GROUP.get(strategy_id), "weight": EQUAL_WEIGHT,
            "score": SCORE.get(direction) if direction else None,
            "proposed": strategy_id in PROPOSED}


def strategy_1_status(conn: sqlite3.Connection | None, active_id: int,
                      timeframe: str) -> dict[str, Any]:
    base = {"strategy_id": "strategy_1", "name": STRATEGY_NAMES["strategy_1"],
            "direction": None, "reason": None, **_telemetry("strategy_1", None)}
    result = None if conn is None else evaluate_strategy_1(conn, active_id, timeframe)
    if result is None:
        return {**base, "status": STATUS_INSUFFICIENT, "reason": "no stored bars yet"}
    if result.validity and result.direction in (Direction.BUY, Direction.SELL, Direction.NEUTRAL):
        return {**base, "status": STATUS_AVAILABLE, "direction": result.direction.value,
                "reason": None, **_telemetry("strategy_1", result.direction.value)}
    reason = result.rejection_reasons[0] if result.rejection_reasons else "no valid result"
    return {**base, "status": STATUS_INSUFFICIENT, "reason": reason}


# History read for the families. Strategy 2's trend average needs 200 minutes, so the window is
# longer than any other rule; the shorter rules simply use the tail they need.
LIVE_MINUTES = 300


# One cached daily-candle list per asset, valid for the UTC day it was built on. Closed days do
# not change within a day, so the anchor is rebuilt only at the 00:00 UTC rollover.
_DAILY_CACHE: dict[int, tuple[str, list[Candle]]] = {}
_DAILY_LOCK = threading.Lock()


def _daily_candles(conn: sqlite3.Connection, active_id: int) -> list[Candle]:
    """UTC daily candles for the anchor. Only closed days are returned, so the day still
    forming is never an anchor."""
    last = _last_second(conn, active_id)
    if last is None:
        return []
    day = datetime.fromtimestamp(last, tz=UTC).date().isoformat()
    with _DAILY_LOCK:
        hit = _DAILY_CACHE.get(active_id)
        if hit is not None and hit[0] == day:
            return hit[1]
    # Three days of seconds: the anchor is the previous complete day, the rest is margin.
    bars = _bars_since(conn, active_id, last - 3 * ANCHOR_SPAN_SECONDS)
    store = SecondBarStore(max_seconds=max(len(bars) + 10, 60))
    for b in bars:
        store.add(b)
    candles = aggregate(store, active_id, "D1", last + 1)
    with _DAILY_LOCK:
        _DAILY_CACHE[active_id] = (day, candles)
    return candles


def _last_closed_minute_end(minute_history: Sequence[Candle]) -> int | None:
    """End epoch of the last complete one-minute candle: the minute the final signal judges."""
    done = [c for c in minute_history if c.is_complete]
    return int(done[-1].close_time.timestamp()) if done else None


def fibo_status(minute_candles: Sequence[Candle] | None, daily: Sequence[Candle],
                timeframe: str) -> dict[str, Any]:
    """Strategy 2 (FIBO REI DAS BINARIAS) on the latest closed minute, with its anchor day."""
    base = {"strategy_id": "strategy_2", "name": STRATEGY_NAMES["strategy_2"],
            "direction": None, "reason": None, **_telemetry("strategy_2", None)}
    if timeframe != "M1":
        return {**base, "status": STATUS_INSUFFICIENT,
                "reason": "defined on one-minute candles; select M1"}
    if not minute_candles:
        return {**base, "status": STATUS_INSUFFICIENT, "reason": "no stored bars yet"}
    view = fibo_view(minute_candles, daily)
    if view.status == "AVAILABLE":
        return {**base, "status": STATUS_AVAILABLE, "direction": view.direction,
                "reason": view.reason, **_telemetry("strategy_2", view.direction),
                "fired": list(view.touched)}
    return {**base, "status": STATUS_INSUFFICIENT, "reason": view.reason}


GAP_WINDOW_SECONDS = 3600


def _gap_telemetry(conn: sqlite3.Connection | None, active_id: int) -> dict[str, Any]:
    """Missing seconds inside the last hour of recorded data: the evidence behind warm-up resets."""
    empty = {"window_seconds": GAP_WINDOW_SECONDS, "gap_count": 0, "max_gap_seconds": 0,
             "missing_seconds": 0}
    last = None if conn is None else _last_second(conn, active_id)
    if last is None:
        return empty
    seconds = [b.second for b in _bars_since(conn, active_id, last - GAP_WINDOW_SECONDS)]
    gaps = [b - a - 1 for a, b in zip(seconds, seconds[1:], strict=False) if b - a > 1]
    return {"window_seconds": GAP_WINDOW_SECONDS, "gap_count": len(gaps),
            "max_gap_seconds": max(gaps, default=0), "missing_seconds": sum(gaps)}


def _minute_candles(conn: sqlite3.Connection, active_id: int) -> list[Candle]:
    """One-minute candles built from stored seconds, ending at the latest second."""
    last = _last_second(conn, active_id)
    if last is None:
        return []
    bars = _bars_since(conn, active_id, last - LIVE_MINUTES * 60 - 60)
    store = SecondBarStore(max_seconds=max(len(bars) + 10, 60))
    for b in bars:
        store.add(b)
    coverage = get_settings().minute_min_coverage_seconds
    return aggregate(store, active_id, "M1", last + 1, min_coverage=coverage)


def family_status(candles: Sequence[Candle] | None, timeframe: str,
                  strategy_id: str) -> dict[str, Any]:
    """A family strategy's status on the latest closed minute. Rules are written per minute.

    `candles` is the minute history built once per request, shared by all five families.
    """
    base = {"strategy_id": strategy_id, "name": STRATEGY_NAMES[strategy_id],
            "direction": None, "reason": None, **_telemetry(strategy_id, None)}
    if timeframe != "M1":
        return {**base, "status": STATUS_INSUFFICIENT,
                "reason": "defined on one-minute candles; select M1"}
    if not candles:
        return {**base, "status": STATUS_INSUFFICIENT, "reason": "no stored bars yet"}
    view = last_minute_direction(candles, strategy_id)
    if view.status == "AVAILABLE":
        return {**base, "status": STATUS_AVAILABLE, "direction": view.direction,
                "reason": view.reason, **_telemetry(strategy_id, view.direction),
                "fired": list(view.fired)}
    return {**base, "status": STATUS_INSUFFICIENT, "reason": view.reason}


def _not_implemented(strategy_id: str) -> dict[str, Any]:
    return {"strategy_id": strategy_id, "name": STRATEGY_NAMES[strategy_id],
            "status": STATUS_NOT_IMPLEMENTED, "direction": None,
            "reason": "report only; no template loaded (see docs/strategies)",
            **_telemetry(strategy_id, None)}


def _group_directions(available: Sequence[dict[str, Any]]) -> dict[str, str]:
    """One direction per correlation group: the majority of its available members.

    A tie inside a group is NEUTRAL. A strategy with no group counts as its own group, so the
    engulfing rules in strategies 4, 6 and 7 cast one vote between them, not three.
    """
    members: dict[str, Counter] = {}
    for index, s in enumerate(available):
        key = s.get("group") or s.get("strategy_id") or f"ungrouped-{index}"
        members.setdefault(key, Counter())[s["direction"]] += 1
    out: dict[str, str] = {}
    for key, votes in members.items():
        buy, sell = votes.get("BUY", 0), votes.get("SELL", 0)
        out[key] = "BUY" if buy > sell else "SELL" if sell > buy else "NEUTRAL"
    return out


def consensus(strategies: Sequence[dict[str, Any]], threshold: int,
              max_opposing: int = MAX_OPPOSING_GROUPS) -> dict[str, Any]:
    """Overall direction only when `threshold` correlation groups agree and at most
    `max_opposing` groups oppose. Counts are groups, not strategies: see _group_directions.
    """
    available = [s for s in strategies if s["status"] == STATUS_AVAILABLE]
    group_votes = _group_directions(available)
    counts = Counter(group_votes.values())
    buy, sell = counts.get("BUY", 0), counts.get("SELL", 0)
    best = max(buy, sell)
    coverage = len(available)
    direction = None
    state = "NO_CONSENSUS"
    reason = None
    if coverage < MIN_COVERAGE:
        reason = (f"only {coverage} of {len(STRATEGY_IDS)} strategies available; "
                  f"{MIN_COVERAGE} needed before a consensus is reported")
    elif best >= threshold and buy != sell and min(buy, sell) <= max_opposing:
        direction = "BUY" if buy > sell else "SELL"
        state = "CONSENSUS"
    score_sum = sum(SCORE[d] for d in group_votes.values())
    return {"state": state, "direction": direction, "buy": buy, "sell": sell,
            "neutral": counts.get("NEUTRAL", 0), "available": coverage,
            "total": len(STRATEGY_IDS), "total_groups": len(set(STRATEGY_GROUP.values())),
            "threshold": threshold, "reason": reason,
            "min_coverage": MIN_COVERAGE, "score_sum": score_sum,
            "max_opposing": max_opposing, "groups": group_votes, "unit": "correlation group"}


def probability_block(conn: sqlite3.Connection | None, active_id: int,
                      expiration: str) -> dict[str, Any]:
    """The combined_sample gate: a lower 95% bound from SHADOW trades of the final signal.

    Reported only when at least MIN_DECIDED decided shadow trades exist at this expiry AND the
    lower bound of the win rate clears the payout breakeven. Otherwise the value is None, so the
    gate stays closed. The key `strategy_1_decided` is kept for the API contract; it now counts
    the shadow trades at this expiry.
    """
    expiry = expiration_seconds(expiration)
    payout = get_settings().paper_payout
    decided, wins = (0, 0) if conn is None else shadow_store.decided_counts(conn, active_id, expiry)
    needed = shadow_store.MIN_DECIDED
    if decided < needed:
        return {"value": None, "statistic": "lower_95_bound",
                "reason": f"not validated: {decided} decided shadow trades at {expiration}, "
                          f"{needed} required",
                "strategy_1_decided": decided}
    lower = shadow_store.wilson_lower(wins, decided)
    breakeven = shadow_store.breakeven(payout)
    if lower <= breakeven:
        return {"value": None, "statistic": "lower_95_bound",
                "reason": f"not validated: lower 95% bound {lower:.3f} does not clear the "
                          f"breakeven {breakeven:.3f} at payout {payout:.2f}",
                "strategy_1_decided": decided}
    return {"value": lower, "statistic": "lower_95_bound",
            "reason": f"lower 95% bound {lower:.3f} clears the breakeven {breakeven:.3f}",
            "strategy_1_decided": decided}


def classification_block(conn: sqlite3.Connection | None, active_id: int) -> dict[str, Any]:
    """What the provider reports for this asset, and what is not verified.

    `category` is the platform's FX/OTC label. The catalogue sets it to UNVERIFIED until a
    provider rule assigns it, so `category_reason` says so instead of guessing. `section` is the
    provider's own product grouping (for example binary, turbo, blitz) and is shown as reported.
    """
    missing = {"provider": None, "section": None, "category": None,
               "category_reason": "asset not found in the catalogue", "availability": None}
    if conn is None:
        return {**missing, "category_reason": "no database connection"}
    row = conn.execute(
        """SELECT i.provider, i.category, i.is_available, d.section, d.enabled, d.is_suspended
           FROM instruments i LEFT JOIN catalogue_detail d USING (instrument_id)
           WHERE i.instrument_id = ?""", (active_id,)).fetchone()
    if row is None:
        return missing
    provider, category, is_available, section, enabled, suspended = row
    if suspended:
        availability = "SUSPENDED"
    elif not enabled or not is_available:
        availability = "DISABLED"
    else:
        availability = "AVAILABLE"
    if category == "UNVERIFIED" or category is None:
        reason = "provider does not assign an FX/OTC category; not verified"
    else:
        reason = "assigned by the catalogue rule " + str(category)
    return {"provider": provider, "section": section, "category": category,
            "category_reason": reason, "availability": availability}


def payout_block(active_id: int) -> dict[str, Any]:
    """The payout the platform uses for breakeven. Only the config assumption exists today.

    No code path reads a broker payout, so `source` is always `config_fallback` and `verified`
    is always False. The value is an assumption, and the breakeven shown with it is derived
    from that assumption, not from the provider.
    """
    payout = get_settings().paper_payout
    return {"value": payout, "source": "config_fallback", "verified": False,
            "updated_at": None, "breakeven": shadow_store.breakeven(payout),
            "active_id": active_id,
            "note": "assumed in configuration; no broker payout feed is implemented"}


def catalogue_block(conn: sqlite3.Connection | None, active_id: int) -> dict[str, Any]:
    empty = {"category": None, "canonical_symbol": None, "last_scan_status": None,
             "last_distinct_closes": None, "last_scanned_at": None}
    if conn is None:
        return empty
    row = conn.execute(
        """SELECT i.category, i.canonical_symbol,
                  (SELECT s.status FROM candle_scans s WHERE s.instrument_id = i.instrument_id
                   ORDER BY s.scanned_at DESC, s.scan_id DESC LIMIT 1),
                  (SELECT s.distinct_closes FROM candle_scans s
                   WHERE s.instrument_id = i.instrument_id
                   ORDER BY s.scanned_at DESC, s.scan_id DESC LIMIT 1),
                  (SELECT s.scanned_at FROM candle_scans s WHERE s.instrument_id = i.instrument_id
                   ORDER BY s.scanned_at DESC, s.scan_id DESC LIMIT 1)
           FROM instruments i WHERE i.instrument_id = ?""",
        (active_id,),
    ).fetchone()
    if row is None:
        return empty
    return {"category": row[0], "canonical_symbol": row[1], "last_scan_status": row[2],
            "last_distinct_closes": row[3], "last_scanned_at": row[4]}


def validation_gates(feed: dict[str, Any], agreement: dict[str, Any],
                     probability: dict[str, Any], threshold: int) -> list[dict[str, Any]]:
    """Each gate with its result and the reason. A final direction needs every gate to pass."""
    # Counted whether or not a direction exists: a veto is exactly "both sides have groups".
    opposing = min(agreement["buy"], agreement["sell"])
    return [
        {"name": "feed_live", "passed": feed["state"] == "LIVE",
         "detail": f"feed {feed['state'].lower()}"},
        {"name": "coverage", "passed": agreement["available"] >= MIN_COVERAGE,
         "detail": f"{agreement['available']} of {len(STRATEGY_IDS)} strategies available; "
                   f"{MIN_COVERAGE} needed"},
        {"name": "consensus", "passed": agreement["state"] == "CONSENSUS",
         "detail": f"{agreement['buy']} buy and {agreement['sell']} sell groups; "
                   f"{threshold} must agree"},
        {"name": "no_strong_veto", "passed": opposing <= agreement["max_opposing"],
         "detail": f"{opposing} opposing group(s); at most {agreement['max_opposing']} allowed"},
        {"name": "combined_sample", "passed": probability["value"] is not None,
         "detail": probability["reason"]},
    ]


def _shadow_block(conn: sqlite3.Connection | None, active_id: int,
                  now_epoch: int) -> dict[str, Any]:
    """Progress toward the combined_sample gate, per expiry, plus candidate frequency.

    `signals_per_15m` counts candidates that passed every gate except combined_sample, in the 15
    minutes before now. It is a rate of candidates, not of trades, and it is zero when unknown.
    """
    payout = get_settings().paper_payout
    needed = shadow_store.MIN_DECIDED
    if conn is None:
        return {"required_decided": needed, "per_expiry": {}, "signals_per_15m": 0,
                "payout": payout}
    stats = shadow_store.stats(conn, active_id, payout)
    per_expiry = {}
    for expiry, s in stats.items():
        per_expiry[f"{expiry // 60}m"] = {
            "decided": s["decided"], "pending": s["pending"], "wins": s["wins"],
            "win_rate": s["win_rate"], "win_rate_lower_95": s["win_rate_lower_95"],
            "breakeven": s["breakeven"], "progress": s["progress"],
        }
    try:
        recent = conn.execute(
            "SELECT COUNT(DISTINCT signal_second) FROM shadow_trades "
            "WHERE asset_id = ? AND expiry_s = 180 AND signal_second >= ?",
            (active_id, now_epoch - 900)).fetchone()[0]
    except sqlite3.OperationalError:
        recent = 0
    advisory = {}
    for expiry, s in shadow_store.stats(conn, active_id, payout, kind="advisory").items():
        advisory[f"{expiry // 60}m"] = {
            "decided": s["decided"], "pending": s["pending"], "wins": s["wins"],
            "win_rate": s["win_rate"], "win_rate_lower_95": s["win_rate_lower_95"],
            "breakeven": s["breakeven"], "progress": s["progress"],
        }
    return {"required_decided": needed, "per_expiry": per_expiry,
            "advisory_per_expiry": advisory,
            "signals_per_15m": int(recent), "payout": payout}


def build_dashboard(conn: sqlite3.Connection | None, active_id: int, timeframe: str,
                    expiration: str, now_epoch: int, threshold: int,
                    max_opposing: int = MAX_OPPOSING_GROUPS) -> dict[str, Any]:
    if timeframe not in TIMEFRAME_SECONDS:
        raise ValueError(f"unsupported timeframe {timeframe!r}")
    feed = feed_status(conn, active_id, now_epoch)
    s1 = strategy_1_status(conn, active_id, timeframe)
    minute_history = _minute_candles(conn, active_id) if conn is not None else []
    daily = _daily_candles(conn, active_id) if conn is not None else []
    strategies = [s1, fibo_status(minute_history, daily, timeframe)] + [
        family_status(minute_history, timeframe, sid) if sid in LIVE_MODULES
        else _not_implemented(sid)
        for sid in STRATEGY_IDS[2:]
    ]
    agreement = consensus(strategies, threshold, max_opposing)
    probability = probability_block(conn, active_id, expiration)
    gates = validation_gates(feed, agreement, probability, threshold)
    failed = next((g["name"] for g in gates if not g["passed"]), None)
    # The final direction is shown only when every gate passes. Otherwise the first failing gate
    # is named, so the reader sees the specific reason and never a generic label.
    final_direction = agreement["direction"] if failed is None else None
    if failed is None:
        final_state = "CONSENSUS"
    elif failed == "feed_live":
        final_state = "FEED_NOT_LIVE"
    elif failed in ("coverage", "consensus", "no_strong_veto"):
        final_state = "NO_CONSENSUS"
    else:
        final_state = "NOT_VALIDATED"
    # Top five needs five assets with results; only one asset is evaluated today.
    evaluated_assets = 1 if s1["status"] == STATUS_AVAILABLE else 0
    return {
        "asset": {"active_id": active_id, **catalogue_block(conn, active_id),
                  **{"classification": classification_block(conn, active_id)}},
        "payout": payout_block(active_id),
        "timeframe": timeframe,
        "expiration": expiration,
        "generated_at": _iso(now_epoch),
        "feed": feed,
        "strategies": strategies,
        "consensus": agreement,
        "gaps": _gap_telemetry(conn, active_id),
        "shadow": _shadow_block(conn, active_id, now_epoch),
        "cadence": cadence_block(conn, now_epoch),
        "final_signal": {
            "direction": final_direction,
            "state": final_state,
            "probability": probability,
            "failed_gate": failed,
            "gates": gates,
            "minute_end": _last_closed_minute_end(minute_history),
        },
        "top_opportunities": {
            "items": [],
            "reason": (f"{evaluated_assets} of 5 assets have a strategy result; "
                       "ranking needs five"),
        },
    }
