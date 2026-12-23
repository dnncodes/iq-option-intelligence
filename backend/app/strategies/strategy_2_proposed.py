"""QUARANTINED LEGACY VARIANT. Not the live Strategy 2.

The live Strategy 2 is FIBO REI DAS BINARIAS (app.strategies.fibo_levels), shown on the
dashboard. This module is kept only so the paper-trading history that stored its
`proposed` flag stays readable. It is not counted in the dashboard consensus or the final
signal. The emitter still evaluates it, and its candidates carry `family_is_proposed`.

PROPOSED Strategy 2 averages: the source's families with a labelled, proposed average type.

Why this module exists: the owner's source indexes a moving-average list (`averages.titles`) that
was never supplied, so the registered Strategy 2 stays BLOCKED (app.strategies.strategy_2). The
owner then allowed a proposal. This module is that proposal, and it is NOT the owner's source:

- Periods: the source's own default inputs (SOURCE_DEFAULTS: fast 2, slow 8, signal 6, trend 200).
- Average type: EXPONENTIAL (app.strategies.indicators.ema) for all four averages. This is the
  proposed choice because the source's MACD families (macd_cross, macd_zero_cross, histogram_cross)
  are defined on MACD, and MACD is built from exponential averages. Nothing else is assumed.
- Family conditions: unchanged from strategy_2.py. Only the averages are proposed.

Every family is reported under its own name, prefixed as `strategy_2_proposed.<family>` by the
selection. Bars where any average is still undefined (warm-up) produce NEUTRAL for every family.
The filter timeframe is 5 minutes from closed one-minute candles (families.closed_buckets); a
bucket with a missing minute is never used, and no gap is filled.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction
from app.strategies import strategy_2 as src
from app.strategies.families import OHLC, Signals, closed_buckets
from app.strategies.indicators import ema
from app.strategies.strategy_2 import SOURCE_DEFAULTS, Bar, Indicators

FAMILIES = tuple(src.FAMILIES)
AVERAGE_TYPE = "EMA"  # proposed; not from the owner's source
FILTER_SECONDS = 300
MIN_BARS = 4  # the outside-bar family reads four closed bars


def _aligned_ema(series: Sequence[float | None], n: int) -> list[float | None]:
    """EMA over the defined part of `series`, returned aligned with the input."""
    idx = [i for i, v in enumerate(series) if v is not None]
    out: list[float | None] = [None] * len(series)
    if len(idx) < n:
        return out
    values = [series[i] for i in idx]
    smoothed = ema(values, n)
    for i, v in zip(idx, smoothed, strict=True):
        out[i] = v
    return out


def _indicators(closes: Sequence[float]) -> Indicators:
    d = SOURCE_DEFAULTS
    fast = ema(closes, d.fast_period)
    slow = ema(closes, d.slow_period)
    trend = ema(closes, d.trend_period)
    macd: list[float | None] = [
        None if f is None or s is None else f - s for f, s in zip(fast, slow, strict=True)
    ]
    signal = _aligned_ema(macd, d.signal_period)
    return Indicators(fast=fast, slow=slow, trend=trend, macd=macd, signal=signal)


def evaluate(bars: Sequence[OHLC], times: Sequence[int] | None = None) -> Signals:
    """Per-bar family directions over one contiguous run of one-minute candles."""
    if times is None:
        raise ValueError("strategy 2 proposed needs the open time of each bar for the filter")
    out: Signals = {f: [] for f in FAMILIES}
    src_bars = [Bar(open=b.open, close=b.close) for b in bars]
    ind = _indicators([b.close for b in bars])
    buckets = closed_buckets(bars, times, FILTER_SECONDS)
    j = 0  # number of filter buckets completed at or before bar t
    for t in range(len(src_bars)):
        while j < len(buckets) and buckets[j].last_index <= t:
            j += 1
        if t < MIN_BARS:
            continue
        filter_bars = [Bar(open=b.bar.open, close=b.bar.close) for b in buckets[max(0, j - 2):j]]
        # Warm-up: no decision until every average is defined at this bar and the one before.
        if any(v is None for v in (ind.fast[t], ind.slow[t], ind.trend[t], ind.macd[t],
                                    ind.signal[t], ind.macd[t - 1], ind.signal[t - 1])):
            continue
        for family, dirs in _directions(src_bars, ind, filter_bars, t).items():
            if dirs is not Direction.NEUTRAL:
                out[family].append((t, dirs))
    return out


def _directions(
    bars: Sequence[Bar], ind: Indicators, filter_bars: Sequence[Bar], t: int
) -> dict[str, Direction]:
    return {
        "engulfing": src._choose(src._engulfing(bars, ind, t, True),
                                 src._engulfing(bars, ind, t, False)),
        "double_engulfing": src._choose(src._double_engulfing(bars, filter_bars, t, True),
                                        src._double_engulfing(bars, filter_bars, t, False)),
        "outside_bar": src._choose(src._outside_bar(bars, t, True),
                                   src._outside_bar(bars, t, False)),
        "macd_cross": src._choose(src._macd_cross(bars, ind, t, True),
                                  src._macd_cross(bars, ind, t, False)),
        "macd_zero_cross": src._choose(src._macd_zero_cross(ind, t, True),
                                       src._macd_zero_cross(ind, t, False)),
        "histogram_cross": src._choose(src._histogram_cross(ind, t, True),
                                       src._histogram_cross(ind, t, False)),
    }
