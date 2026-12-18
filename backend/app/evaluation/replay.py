"""Replay stored one-second bars through Strategy 1 and score the signals.

Pipeline (no parameter is tuned here):
1. Stored seconds -> closed one-minute candles (partial minutes are never used).
2. Strategy 1 is evaluated at every closed minute on the last MIN_CANDLES
   contiguous candles only. A gap makes the window unavailable, so no signal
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
from app.evaluation.outcomes import Labelled, Signal, label
from app.evaluation.stats import Summary, embargoed_split, summarise
from app.market.candles import SecondBar, SecondBarStore, aggregate
from app.storage.bars import SecondBarRepository
from app.strategies.strategy_1 import MIN_CANDLES, contiguous_tail, crossover_direction

EXPIRIES = (120, 180, 300)
TIMEFRAME = "M1"
SPAN = TIMEFRAME_SECONDS[TIMEFRAME]


def strategy_1_signals(candles: Sequence[Candle]) -> list[Signal]:
    """Signals from closed candles. Each decision uses only the last MIN_CANDLES minutes."""
    complete = sorted((c for c in candles if c.is_complete), key=lambda c: c.open_time)
    signals: list[Signal] = []
    for k in range(MIN_CANDLES - 1, len(complete)):
        window = contiguous_tail(complete[k + 1 - MIN_CANDLES : k + 1], SPAN)
        if len(window) != MIN_CANDLES:
            continue  # a gap inside the window: no decision, as in the live template
        direction = crossover_direction([c.close for c in window])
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


def run(conn: sqlite3.Connection, active_id: int, train_fraction: float = 0.5) -> Report:
    bars = load_bars(conn, active_id)
    if not bars:
        empty: dict[int, Summary] = {e: Summary(e) for e in EXPIRIES}
        return Report(0, 0, 0, empty, empty)
    store = SecondBarStore(max_seconds=len(bars) + 10)
    for b in bars:
        store.add(b)
    now_second = bars[-1].second + 1
    candles = aggregate(store, active_id, TIMEFRAME, now_second)
    signals = strategy_1_signals(candles)
    by_second = {b.second: b for b in bars}
    labelled: list[Labelled] = [label(s, by_second, e) for s in signals for e in EXPIRIES]
    train_sig, test_sig = embargoed_split(
        signals, key=lambda s: s.second, train_fraction=train_fraction,
        embargo_seconds=max(EXPIRIES) + 1,
    )
    train_keys = {(s.second, s.direction) for s in train_sig}
    test_keys = {(s.second, s.direction) for s in test_sig}
    train = [r for r in labelled if (r.signal.second, r.signal.direction) in train_keys]
    test = [r for r in labelled if (r.signal.second, r.signal.direction) in test_keys]
    return Report(
        bars_stored=len(bars),
        candles_closed=sum(1 for c in candles if c.is_complete),
        signals=len(signals),
        train={e: summarise(train, e) for e in EXPIRIES},
        test={e: summarise(test, e) for e in EXPIRIES},
    )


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


if __name__ == "__main__":
    main()
