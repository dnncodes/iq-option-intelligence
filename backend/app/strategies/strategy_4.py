"""Strategy 4 "Setup CIRCULO Pro": engulfing markers and two-bar UP/DOWN arrows.

Source: docs/strategies/source/strategy_4_setup_circulo_pro.txt. Only the marker conditions are
signals. The EMA colouring, the 10-bar channel and the unused EMAs are not signals and are not
implemented here.

Each family is written exactly as the source writes it, including `close[2] >= open` and
`close[2] <= open` in the engulfing rules (flagged for owner confirmation in the report).

BUY  bull_engulfing: close[1] < open[1], close > open, close > high[1], close[2] >= open
SELL bear_engulfing: close[1] > open[1], close < open, close < low[1], close[2] <= open
BUY  bull_up:        close > close[1], close[1] > open[2], close[3] > close[2]
SELL bear_down:      close < close[1], close[1] < open[2], close[3] < close[2]
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction
from app.strategies.families import OHLC, Signals

FAMILIES = ("bull_engulfing", "bear_engulfing", "bull_up", "bear_down")
MIN_BARS = 4  # the UP/DOWN rules read bar i-3


def evaluate(bars: Sequence[OHLC], times: Sequence[int] | None = None) -> Signals:
    out: Signals = {f: [] for f in FAMILIES}
    for i in range(2, len(bars)):
        c, p1, p2 = bars[i], bars[i - 1], bars[i - 2]
        if p1.red and c.green and c.close > p1.high and p2.close >= c.open:
            out["bull_engulfing"].append((i, Direction.BUY))
        elif p1.green and c.red and c.close < p1.low and p2.close <= c.open:
            out["bear_engulfing"].append((i, Direction.SELL))
        if i >= 3:
            p3 = bars[i - 3]
            if c.close > p1.close and p1.close > p2.open and p3.close > p2.close:
                out["bull_up"].append((i, Direction.BUY))
            if c.close < p1.close and p1.close < p2.open and p3.close < p2.close:
                out["bear_down"].append((i, Direction.SELL))
    return out
