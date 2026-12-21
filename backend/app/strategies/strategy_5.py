"""Strategy 5 "Trader Price 2024": sequential count and setup events. No trade direction.

Source: docs/strategies/source/strategy_5_trader_price_2024.txt.

TDU counts consecutive bars with close > close[4]; TDD counts consecutive bars with
close < close[4]. A setup is a count that reaches 9. The source plots the setup levels and
says nothing about whether to trade the reversal or the continuation, so this module reports
setup EVENTS only, with Direction.NEUTRAL. The td_reversal_* families are a candidate rule that is
not in the source (see FAMILIES); they are labelled as candidates and selected on training data.

Convention for the first count: the count starts at bar 4 (the first bar with close[4]). A
prior count that does not exist is treated as 0, which is the reading of TDU[1] + 1 at the first
bar. This is flagged in the report for owner confirmation.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction
from app.strategies.families import OHLC, Signals

# td_setup_* are events from the source (no direction). td_reversal_* are a PROPOSED direction
# convention, NOT in the owner's source: after a completed up-count of 9 trade SELL, after a
# down-count of 9 trade BUY. The owner approved this proposal for evaluation. It is labelled
# `proposed` in every output and is selected only by the training-period rule in
# app.evaluation.selection, like every other family.
FAMILIES = ("td_setup_sell", "td_setup_buy", "td_reversal_sell", "td_reversal_buy")
EVENT_FAMILIES = ("td_setup_sell", "td_setup_buy")
PROPOSED_FAMILIES = ("td_reversal_sell", "td_reversal_buy")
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
            out["td_reversal_sell"].append((i, Direction.SELL))
        if down == SETUP_COUNT:
            out["td_setup_buy"].append((i, Direction.NEUTRAL))
            out["td_reversal_buy"].append((i, Direction.BUY))
    return out
