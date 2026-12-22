"""Live direction of strategies 3-7 on the latest closed one-minute candle.

Each family is a pure rule (see docs/strategies). This module asks every family what it says
about the LAST closed minute of the most recent contiguous run, and nothing earlier.

Rules, each deliberate:
- PROPOSED families (strategy_5 td_reversal_*) are never counted: they are not admitted.
- A family that fires BUY and another that fires SELL on the same minute is a conflict, which
  gives NEUTRAL. The platform does not pick a side for the user.
- Minutes with missing seconds are excluded: a partial minute is never evaluated.
- Too little contiguous history gives INSUFFICIENT_DATA with the number of minutes needed. A gap
  is never bridged.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from types import ModuleType

from app.contracts.models import Candle, Direction
from app.evaluation.family_replay import contiguous_runs
from app.strategies import (
    strategy_3,
    strategy_4,
    strategy_5,
    strategy_6,
    strategy_7,
)
from app.strategies.families import OHLC

LIVE_MODULES: dict[str, ModuleType] = {
    "strategy_3": strategy_3,
    "strategy_4": strategy_4,
    "strategy_5": strategy_5,
    "strategy_6": strategy_6,
    "strategy_7": strategy_7,
}


@dataclass(frozen=True)
class LiveView:
    status: str  # "AVAILABLE" or "INSUFFICIENT_DATA"
    direction: str | None  # BUY, SELL or NEUTRAL when available
    reason: str | None
    fired: tuple[str, ...] = field(default=())


def last_minute_direction(candles: Sequence[Candle], strategy_id: str) -> LiveView:
    module = LIVE_MODULES[strategy_id]
    needed = module.MIN_BARS
    # A minute built from only some of its seconds is not a candle the rules may read.
    complete = [c for c in candles if c.is_complete]
    runs = contiguous_runs(complete)
    run = runs[-1] if runs else []
    if len(run) < needed:
        return LiveView("INSUFFICIENT_DATA", None,
                        f"needs {needed} contiguous minutes, has {len(run)}")
    bars = [OHLC(open=c.open, high=c.high, low=c.low, close=c.close) for c in run]
    times = [int(c.open_time.timestamp()) for c in run]
    last = len(bars) - 1
    proposed = set(getattr(module, "PROPOSED_FAMILIES", ()))
    buys: list[str] = []
    sells: list[str] = []
    for family, hits in module.evaluate(bars, times).items():
        if family in proposed:
            continue
        for index, direction in hits:
            if index != last:
                continue
            if direction is Direction.BUY:
                buys.append(family)
            elif direction is Direction.SELL:
                sells.append(family)
    fired = tuple(buys + sells)
    if buys and sells:
        return LiveView("AVAILABLE", Direction.NEUTRAL.value,
                        "families disagree on the last minute", fired)
    if buys:
        return LiveView("AVAILABLE", Direction.BUY.value, None, fired)
    if sells:
        return LiveView("AVAILABLE", Direction.SELL.value, None, fired)
    return LiveView("AVAILABLE", Direction.NEUTRAL.value, "no family fired on the last minute", ())
