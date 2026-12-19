"""Strategy 3 "King": SMA(21) and EMA(5) of close, with a three-candle colour pattern.

Source: docs/strategies/source/strategy_3_king.txt. Families are kept separate, as the
owner decided: the source ORs the pattern and the crossover, but each is reported on its own.

BUY  pattern:   close > SMA and bars[-3] red, bars[-2] green, bars[-1] green
SELL pattern:   close < SMA and bars[-3] green, bars[-2] red, bars[-1] red
BUY  crossover: EMA crosses above SMA (indicators.crossover)
SELL crossover: EMA crosses below SMA (indicators.crossunder)

Evaluated on closed candles only. The first defined SMA value is bar 20, so the earliest bar
with a signal is bar 21 (the crossover needs bar i-1 as well).
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction
from app.strategies.families import OHLC, Signals
from app.strategies.indicators import crossover, crossunder, ema, sma

SMA_PERIOD = 21
EMA_PERIOD = 5
FAMILIES = ("pattern_buy", "pattern_sell", "crossover_buy", "crossover_sell")
MIN_BARS = SMA_PERIOD + 1  # bar 21 is the first with a defined crossover


def evaluate(bars: Sequence[OHLC], times: Sequence[int] | None = None) -> Signals:
    closes = [b.close for b in bars]
    sma_v = sma(closes, SMA_PERIOD)
    ema_v = ema(closes, EMA_PERIOD)
    out: Signals = {f: [] for f in FAMILIES}
    for i in range(len(bars)):
        s = sma_v[i]
        if s is None:
            continue
        if i >= 3:
            b3, b2, b1 = bars[i - 3], bars[i - 2], bars[i - 1]
            if closes[i] > s and b3.red and b2.green and b1.green:
                out["pattern_buy"].append((i, Direction.BUY))
            if closes[i] < s and b3.green and b2.red and b1.red:
                out["pattern_sell"].append((i, Direction.SELL))
        if crossover(ema_v, sma_v, i):
            out["crossover_buy"].append((i, Direction.BUY))
        if crossunder(ema_v, sma_v, i):
            out["crossover_sell"].append((i, Direction.SELL))
    return out
