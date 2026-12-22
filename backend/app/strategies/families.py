"""Shared candle helpers for the strategy families.

OHLC is the bar shape used by strategies 3–7. The helpers only describe a bar; each strategy
module decides what the bars mean. Nothing here chooses a rule.

Closed-bucket rule (used by strategy 7's filter timeframe): a bucket of `size` seconds is usable
only when every one-minute candle inside it is present and contiguous, and it is closed at the
index of its last minute. A bucket that is incomplete is never produced, so no gap is filled.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from app.contracts.models import Direction

# family name -> [(bar index, direction)]. Event-only families use Direction.NEUTRAL.
Signals = dict[str, list[tuple[int, Direction]]]


@dataclass(frozen=True)
class OHLC:
    open: float
    high: float
    low: float
    close: float

    def __post_init__(self) -> None:
        values = (self.open, self.high, self.low, self.close)
        if not all(math.isfinite(v) and v > 0 for v in values):
            raise ValueError("OHLC values must be finite and positive")
        if not (self.low <= min(self.open, self.close)
                and self.high >= max(self.open, self.close) and self.low <= self.high):
            raise ValueError("OHLC high and low must bracket open and close")

    @property
    def body(self) -> float:
        return abs(self.close - self.open)

    @property
    def red(self) -> bool:
        return self.close < self.open

    @property
    def green(self) -> bool:
        return self.close > self.open


@dataclass(frozen=True)
class ClosedBucket:
    last_index: int  # index of the one-minute candle that closes the bucket
    bar: OHLC


def closed_buckets(bars: Sequence[OHLC], times: Sequence[int], size: int,
                   minute: int = 60) -> list[ClosedBucket]:
    """Complete buckets of `size` seconds, aligned to multiples of `size`, sorted by last_index.

    `bars` and `times` are one contiguous run: times[k+1] - times[k] == minute. A bucket is
    produced only if all of its minutes are present in the run.
    """
    per = size // minute
    if size % minute or per <= 0:
        raise ValueError("bucket size must be a whole number of minutes")
    out: list[ClosedBucket] = []
    for k in range(len(bars) - per + 1):
        start = times[k]
        if start % size:
            continue
        if any(times[k + j] != start + j * minute for j in range(per)):
            continue
        chunk = bars[k:k + per]
        bar = OHLC(
            open=chunk[0].open,
            high=max(c.high for c in chunk),
            low=min(c.low for c in chunk),
            close=chunk[-1].close,
        )
        out.append(ClosedBucket(k + per - 1, bar))
    return out
