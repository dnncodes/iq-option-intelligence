"""Strategy 5 "Trader Price 2024": sequential count and setup events. No trade direction.

Source: docs/strategies/source/strategy_5_trader_price_2024.txt.

TDU counts consecutive bars with close > close[4]; TDD counts consecutive bars with
close < close[4]. A setup is a count that reaches 9. The source plots the setup levels and
says nothing about whether to trade the reversal or the continuation, so this module reports
setup EVENTS only, with Direction.NEUTRAL. It never produces BUY or SELL.

Convention for the first count: the count starts at bar 4 (the first bar with close[4]). A
prior count that does not exist is treated as 0, which is the reading of TDU[1] + 1 at the first
bar. This is flagged in the report for owner confirmation.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction
from app.strategies.families import OHLC, Signals

FAMILIES = ("td_setup_sell", "td_setup_buy")
SETUP_COUNT = 9
LOOKBACK = 4
MIN_BARS = LOOKBACK + 1


def evaluate(bars: Sequence[OHLC], times: Sequence[int] | None = None) -> Signals:
    out: Signals = {f: [] for f in FAMILIES}
    up = down = 0
    for i in range(LOOKBACK, len(bars)):
        c, past = bars[i].close, bars[i - LOOKBACK].close
        up = up + 1 if c > past else 0
        down = down + 1 if c < past else 0
        if up == SETUP_COUNT:
            out["td_setup_sell"].append((i, Direction.NEUTRAL))
        if down == SETUP_COUNT:
            out["td_setup_buy"].append((i, Direction.NEUTRAL))
    return out
