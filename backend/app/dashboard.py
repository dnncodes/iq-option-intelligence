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

from app.config import sqlite_path
from app.contracts.models import TIMEFRAME_SECONDS, Candle, Direction, StrategyResult
from app.evaluation.defaults import QUALITY
from app.evaluation.replay import history_summary
from app.evaluation.stats import Summary
from app.market.candles import SecondBar, SecondBarStore, aggregate
from app.strategies.live import LIVE_MODULES, last_minute_direction
from app.strategies.strategy_1 import Strategy1Template

STRATEGY_IDS = tuple(f"strategy_{i}" for i in range(1, 8))
STRATEGY_NAMES = {
    "strategy_1": "Moving-average crossover (EvertonScript)",
    "strategy_2": "ASSALTANDO A IQ1",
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
    store = SecondBarStore(max_seconds=len(bars) + 10)
    for b in bars:
        store.add(b)
    candles: list[Candle] = aggregate(store, active_id, timeframe, last + 1)
    template = Strategy1Template(lambda _i, _tf: candles)
    return template.evaluate(active_id, timeframe, datetime.fromtimestamp(last, tz=UTC))


# Strategies that read the same price pattern. Telemetry shows the group; the consensus counts
# each strategy once (see the module note on correlated votes).
STRATEGY_GROUP = {"strategy_1": "ma_cross", "strategy_3": "king", "strategy_4": "engulfing",
                  "strategy_5": "td_count", "strategy_6": "engulfing", "strategy_7": "engulfing"}
# Equal weights until a validated weighting exists. Recorded in every response.
EQUAL_WEIGHT = 1.0
MIN_COVERAGE = 6  # of 7 strategies must be available before any consensus is reported
SCORE = {"BUY": 1, "SELL": -1, "NEUTRAL": 0}


def _telemetry(strategy_id: str, direction: str | None) -> dict[str, Any]:
    """Raw score, weight and group for one strategy. Score is None when no direction exists."""
    return {"group": STRATEGY_GROUP.get(strategy_id), "weight": EQUAL_WEIGHT,
            "score": SCORE.get(direction) if direction else None}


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


STRATEGY_2_REASON = ("not implemented: the averages list was never supplied "
                     "(see docs/strategies/strategy_2.md)")
LIVE_MINUTES = 90  # history read for the families; the longest rule needs 22 minutes


def _minute_candles(conn: sqlite3.Connection, active_id: int) -> list[Candle]:
    """One-minute candles built from stored seconds, ending at the latest second."""
    last = _last_second(conn, active_id)
    if last is None:
        return []
    bars = _bars_since(conn, active_id, last - LIVE_MINUTES * 60 - 60)
    store = SecondBarStore(max_seconds=len(bars) + 10)
    for b in bars:
        store.add(b)
    return aggregate(store, active_id, "M1", last + 1)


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
    reason = STRATEGY_2_REASON if strategy_id == "strategy_2" else \
        "report only; no template loaded (see docs/strategies)"
    return {"strategy_id": strategy_id, "name": STRATEGY_NAMES[strategy_id],
            "status": STATUS_NOT_IMPLEMENTED, "direction": None, "reason": reason,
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


def consensus(strategies: Sequence[dict[str, Any]], threshold: int) -> dict[str, Any]:
    """Overall direction only when at least `threshold` correlation groups agree and win.

    `threshold` counts groups, not strategies: see _group_directions.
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
    elif best >= threshold and buy != sell:
        direction = "BUY" if buy > sell else "SELL"
        state = "CONSENSUS"
    score_sum = sum(SCORE[d] for d in group_votes.values())
    return {"state": state, "direction": direction, "buy": buy, "sell": sell,
            "neutral": counts.get("NEUTRAL", 0), "available": coverage,
            "total": len(STRATEGY_IDS), "threshold": threshold, "reason": reason,
            "min_coverage": MIN_COVERAGE, "score_sum": score_sum,
            "groups": group_votes, "unit": "correlation group"}


def probability_block(conn: sqlite3.Connection | None, active_id: int,
                      expiration: str) -> dict[str, Any]:
    """The final signal has no validated history yet, so no probability is reported."""
    if conn is None:
        decided = 0
    else:
        summary = cached_history_summary(conn, active_id, expiration_seconds(expiration))
        decided = summary.decided
    if decided < MIN_DECIDED_FOR_PROBABILITY:
        reason = (f"not validated: {decided} decided Strategy 1 trades at {expiration}, "
                  f"{MIN_DECIDED_FOR_PROBABILITY} required")
    else:
        reason = ("not validated: no history exists yet for combined (consensus) signals; "
                  "Strategy 1 history alone does not describe the final signal")
    # "statistic" names what a future non-null value would mean, so a point estimate can never
    # be displayed as a probability. Only a lower confidence bound may be reported.
    return {"value": None, "statistic": "lower_95_bound", "reason": reason,
            "strategy_1_decided": decided}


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


def build_dashboard(conn: sqlite3.Connection | None, active_id: int, timeframe: str,
                    expiration: str, now_epoch: int, threshold: int) -> dict[str, Any]:
    if timeframe not in TIMEFRAME_SECONDS:
        raise ValueError(f"unsupported timeframe {timeframe!r}")
    feed = feed_status(conn, active_id, now_epoch)
    s1 = strategy_1_status(conn, active_id, timeframe)
    minute_history = _minute_candles(conn, active_id) if conn is not None else []
    strategies = [s1] + [
        family_status(minute_history, timeframe, sid) if sid in LIVE_MODULES
        else _not_implemented(sid)
        for sid in STRATEGY_IDS[1:]
    ]
    agreement = consensus(strategies, threshold)
    # A consensus built on bars that stopped arriving is not a current signal.
    live = feed["state"] == "LIVE"
    probability = probability_block(conn, active_id, expiration)
    # A final direction needs a validated probability for the combined signal. None exists yet,
    # so a consensus is shown in the consensus block but never as a final BUY or SELL.
    validated = probability["value"] is not None
    if agreement["direction"] is None:
        final_direction, final_state = None, agreement["state"]
    elif not live:
        final_direction, final_state = None, "FEED_NOT_LIVE"
    elif not validated:
        final_direction, final_state = None, "NOT_VALIDATED"
    else:
        final_direction, final_state = agreement["direction"], "CONSENSUS"
    # Top five needs five assets with results; only one asset is evaluated today.
    evaluated_assets = 1 if s1["status"] == STATUS_AVAILABLE else 0
    return {
        "asset": {"active_id": active_id, **catalogue_block(conn, active_id)},
        "timeframe": timeframe,
        "expiration": expiration,
        "generated_at": _iso(now_epoch),
        "feed": feed,
        "strategies": strategies,
        "consensus": agreement,
        "final_signal": {
            "direction": final_direction,
            "state": final_state,
            "probability": probability,
        },
        "top_opportunities": {
            "items": [],
            "reason": (f"{evaluated_assets} of 5 assets have a strategy result; "
                       "ranking needs five"),
        },
    }
