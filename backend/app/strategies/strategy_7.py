"""Strategy 7 "Double Engulfing": engulfing on the signal timeframe AND on the 5-minute filter.

Source: docs/strategies/source/strategy_7_double_engulfing.txt. The double-engulfing family is the
source default (its visibility is on). The engulfing family needs the averages, which were not
supplied, so it is not implemented here and stays BLOCKED.

Filter timeframe: 5-minute buckets built from one-minute candles (families.closed_buckets). The
filter offsets are the two most recent COMPLETE buckets at bar i, meaning buckets whose last
minute is at or before bar i. A bucket with a missing minute is never used.

BUY  double_engulfing: filter f1 green, f2 red, f1.close > f2.open, f1.open <= f2.close,
                       body(f1) > body(f2)
                  AND  bar i green, bar i-1 red, close > open[1], open <= close[1],
                       body > body[1]
SELL is the mirror image.

Cross-checked against strategy_2's double-engulfing family in tests.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction
from app.strategies.families import OHLC, Signals, closed_buckets

FILTER_SECONDS = 300
FAMILIES = ("double_engulfing_buy", "double_engulfing_sell")
MIN_BARS = 10  # two complete 5-minute buckets need ten one-minute candles


def _filter_buy(f1: OHLC, f2: OHLC) -> bool:
    return (f1.green and f2.red and f1.close > f2.open and f1.open <= f2.close
            and f1.body > f2.body)


def _filter_sell(f1: OHLC, f2: OHLC) -> bool:
    return (f1.red and f2.green and f1.close < f2.open and f1.open >= f2.close
            and f1.body > f2.body)


def evaluate(bars: Sequence[OHLC], times: Sequence[int] | None = None) -> Signals:
    if times is None:
        raise ValueError("strategy 7 needs the open time of each bar to build the filter")
    out: Signals = {f: [] for f in FAMILIES}
    buckets = closed_buckets(bars, times, FILTER_SECONDS)
    j = 0  # number of buckets completed at or before bar i
    for i in range(1, len(bars)):
        while j < len(buckets) and buckets[j].last_index <= i:
            j += 1
        if j < 2:
            continue
        f1, f2 = buckets[j - 1].bar, buckets[j - 2].bar
        c, p = bars[i], bars[i - 1]
        if (_filter_buy(f1, f2) and c.green and p.red and c.close > p.open
                and c.open <= p.close and c.body > p.body):
            out["double_engulfing_buy"].append((i, Direction.BUY))
        if (_filter_sell(f1, f2) and c.red and p.green and c.close < p.open
                and c.open >= p.close and c.body > p.body):
            out["double_engulfing_sell"].append((i, Direction.SELL))
    return out
