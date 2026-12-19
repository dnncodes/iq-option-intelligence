"""Strategy 6 "IQSignal": single-bar engulfing arrows.

Source: docs/strategies/source/strategy_6_iqsignal.txt. Written exactly as the source writes it.
Note the fourth clause uses close[1] against the current open. Strategy 4's engulfing uses
close[2] for the same position, so the two families are NOT identical and are reported
separately in the audit.

BUY  engulfing: close[1] < open[1], close > open, close > high[1], close[1] >= open
SELL engulfing: close[1] > open[1], close < open, close < low[1], close[1] <= open
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction
from app.strategies.families import OHLC, Signals

FAMILIES = ("engulfing_buy", "engulfing_sell")
MIN_BARS = 2


def evaluate(bars: Sequence[OHLC], times: Sequence[int] | None = None) -> Signals:
    out: Signals = {f: [] for f in FAMILIES}
    for i in range(1, len(bars)):
        c, p = bars[i], bars[i - 1]
        if p.red and c.green and c.close > p.high and p.close >= c.open:
            out["engulfing_buy"].append((i, Direction.BUY))
        if p.green and c.red and c.close < p.low and p.close <= c.open:
            out["engulfing_sell"].append((i, Direction.SELL))
    return out
