"""Replay stored one-second bars through Strategy 1 and score the signals.

Pipeline (no parameter is chosen here; see optimise.py for the selection rule):
1. Stored seconds -> closed one-minute candles (partial minutes are never used).
2. Strategy 1 is evaluated at every closed minute on the last `window` contiguous
   candles only. A gap makes the window unavailable, so no signal
   is produced across a missing period.
3. Each signal is labelled at 2, 3 and 5 minutes with the evaluation layer.
4. Results are split by time with an embargo; the test part is the headline.
"""

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.contracts.models import TIMEFRAME_SECONDS, Candle, Direction
from app.evaluation.defaults import QUALITY
from app.evaluation.outcomes import Labelled, Signal, label
from app.evaluation.stats import Summary, summarise
from app.market.candles import SecondBar, SecondBarStore, aggregate
from app.storage.bars import SecondBarRepository
from app.strategies.strategy_1 import (
    FAST_PERIOD,
    SIGNAL_PERIOD,
    SLOW_PERIOD,
    contiguous_tail,
    crossover_direction,
)

EXPIRIES = QUALITY.expiries_seconds
TIMEFRAME = "M1"
SPAN = TIMEFRAME_SECONDS[TIMEFRAME]


@dataclass(frozen=True)
class Params:
    fast: int = FAST_PERIOD
    slow: int = SLOW_PERIOD
    signal: int = SIGNAL_PERIOD

    @property
    def window(self) -> int:
        """Candles a decision needs: the slow average plus the signal smoothing."""
        return self.slow + self.signal


SOURCE_PARAMS = Params()


def strategy_1_signals(candles: Sequence[Candle], params: Params = SOURCE_PARAMS) -> list[Signal]:
    """Signals from closed candles. Each decision uses only the last `params.window` minutes."""
    complete = sorted((c for c in candles if c.is_complete), key=lambda c: c.open_time)
    signals: list[Signal] = []
    w = params.window
    for k in range(w - 1, len(complete)):
        window = contiguous_tail(complete[k + 1 - w : k + 1], SPAN)
        if len(window) != w:
            continue  # a gap inside the window: no decision, as in the live template
        direction = crossover_direction(
            [c.close for c in window], params.fast, params.slow, params.signal
        )
        if direction in (Direction.BUY, Direction.SELL):
            decision_second = int(complete[k].close_time.timestamp()) - 1
            signals.append(Signal(decision_second, direction.value))
    return signals


@dataclass(frozen=True)
class Report:
    bars_stored: int
    candles_closed: int
    signals: int
    train: dict[int, Summary]
    test: dict[int, Summary]


def load_bars(conn: sqlite3.Connection, active_id: int) -> list[SecondBar]:
    repo = SecondBarRepository(conn)
    rows = conn.execute(
        "SELECT MIN(second), MAX(second) FROM second_bars WHERE instrument_id = ?", (active_id,)
    ).fetchone()
    if rows[0] is None:
        return []
    return repo.bars(active_id, rows[0], rows[1] + 1)


@dataclass(frozen=True)
class Prepared:
    """Stored bars and their closed candles, loaded once and reused across parameter sets."""

    by_second: dict[int, SecondBar]
    candles: list[Candle]
    first_second: int
    last_second: int


def prepare(conn: sqlite3.Connection, active_id: int) -> Prepared | None:
    bars = load_bars(conn, active_id)
    if not bars:
        return None
    store = SecondBarStore(max_seconds=len(bars) + 10)
    for b in bars:
        store.add(b)
    candles = aggregate(store, active_id, TIMEFRAME, bars[-1].second + 1)
    return Prepared(
        by_second={b.second: b for b in bars},
        candles=candles,
        first_second=bars[0].second,
        last_second=bars[-1].second,
    )


def run_prepared(
    prepared: Prepared | None,
    train_fraction: float = QUALITY.train_fraction,
    params: Params = SOURCE_PARAMS,
) -> Report:
    if prepared is None:
        empty: dict[int, Summary] = {e: Summary(e) for e in EXPIRIES}
        return Report(0, 0, 0, empty, empty)
    signals = strategy_1_signals(prepared.candles, params)
    labelled: list[Labelled] = [
        label(s, prepared.by_second, e) for s in signals for e in EXPIRIES
    ]
    # One fixed time cutoff for every parameter set, so candidates share the same periods.
    span = prepared.last_second - prepared.first_second
    cutoff = prepared.first_second + int(span * train_fraction)
    embargo = QUALITY.embargo_seconds
    train = [r for r in labelled if r.signal.second < cutoff]
    test = [r for r in labelled if r.signal.second >= cutoff + embargo]
    return Report(
        bars_stored=len(prepared.by_second),
        candles_closed=sum(1 for c in prepared.candles if c.is_complete),
        signals=len(signals),
        train={e: summarise(train, e) for e in EXPIRIES},
        test={e: summarise(test, e) for e in EXPIRIES},
    )


def run(
    conn: sqlite3.Connection,
    active_id: int,
    train_fraction: float = QUALITY.train_fraction,
    params: Params = SOURCE_PARAMS,
) -> Report:
    return run_prepared(prepare(conn, active_id), train_fraction, params)


def _line(s: Summary) -> str:
    if s.decided == 0:
        return f"  {s.expiry_seconds // 60} min: no decided trades"
    lo, hi = s.interval() or (0, 1)
    rate = s.win_rate or 0.0
    return (f"  {s.expiry_seconds // 60} min: n={s.decided} wins={s.wins} losses={s.losses} "
            f"ties={s.ties} unresolved={s.unresolved} rate={rate:.3f} "
            f"95% CI=[{lo:.3f}, {hi:.3f}]")


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay stored bars through Strategy 1.")
    parser.add_argument("--db", default="data/iq_intelligence.db")
    parser.add_argument("--active", type=int, default=1861)
    args = parser.parse_args()
    conn = sqlite3.connect(str(Path(args.db)), isolation_level=None)
    report = run(conn, args.active)
    conn.close()
    print(f"bars stored: {report.bars_stored}  closed minutes: {report.candles_closed}  "
          f"signals: {report.signals}")
    print("TEST (out-of-sample, headline):")
    for e in EXPIRIES:
        print(_line(report.test[e]))
    print("TRAIN (reference only):")
    for e in EXPIRIES:
        print(_line(report.train[e]))


def history_summary(conn: sqlite3.Connection, active_id: int, expiry_seconds: int,
                    params: Params = SOURCE_PARAMS) -> Summary:
    """Summary of every Strategy 1 signal on stored history at one expiry. No split."""
    prepared = prepare(conn, active_id)
    if prepared is None:
        return Summary(expiry_seconds)
    signals = strategy_1_signals(prepared.candles, params)
    results = [label(s, prepared.by_second, expiry_seconds) for s in signals]
    return summarise(results, expiry_seconds)


if __name__ == "__main__":
    main()
