"""FIBO REI DAS BINARIAS: higher-timeframe Fibonacci levels as the `fibo_levels` factor group.

Ported from the Lua indicator "FIBO REI DAS BINARIAS" (docs/strategies/strategy_2_fibo.md).

Anchor. The anchor for a one-minute chart is the previous COMPLETED UTC daily candle. A candle
still forming is never used, and neither is one that closes after the minute being judged.

Levels, from the anchor's high, low, open and close (Lua `fibo_points`):
    M0 = (low + high) / 2,  Mx = high,  Mn = low
    bearish (close < open): Tx1 = M0 + (high - M0) * 0.236, Tx2 = M0 + (high - M0) * 0.618,
                            Tx3 = M0 + (low - M0) * 0.236,  Tx4 = M0 + (low - M0) * 0.53
    bullish (close > open): Tx1 = M0 + (high - M0) * 0.53,  Tx2 = M0 + (high - M0) * 0.236,
                            Tx3 = M0 + (low - M0) * 0.618,  Tx4 = M0 + (low - M0) * 0.236
    doji (close == open) or zero range (high == low): no Tx level is defined. The Lua script
    leaves them stale. Here the strategy abstains (NEUTRAL) instead of inventing levels.

Direction, on the last closed one-minute candle. A level is a reaction when the candle touches
it within a band of ZONE_TOLERANCE * anchor range:
    BUY  when its low reaches the level and it closes above the band (the level held),
    SELL when its high reaches the level and it closes below the band (the level rejected).
One side across all levels gives that side. Both sides give NEUTRAL (a conflict). Neither gives
NEUTRAL. The rule reads only the minute it judges, and the anchor is fixed before that minute.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from app.contracts.models import Candle, Direction
from app.evaluation.family_replay import contiguous_runs

ZONE_TOLERANCE = 0.02  # band half-width, as a fraction of the anchor's high-low range
ANCHOR_SPAN_SECONDS = 86_400  # the anchor is one UTC day; daily candles are built to match

# Tx ratios from the Lua source: (side, ratio) for Tx1..Tx4, side = the anchor high or low.
_BEARISH = (("high", 0.236), ("high", 0.618), ("low", 0.236), ("low", 0.53))
_BULLISH = (("high", 0.53), ("high", 0.236), ("low", 0.618), ("low", 0.236))


@dataclass(frozen=True)
class FiboView:
    status: str  # "AVAILABLE" or "INSUFFICIENT_DATA"
    direction: str | None  # BUY, SELL or NEUTRAL when available
    reason: str | None
    touched: tuple[str, ...] = field(default=())


def levels_for(anchor: Candle) -> dict[str, float] | None:
    """M0, Mx, Mn and Tx1..Tx4 for one anchor candle. None for a doji or a zero-range candle."""
    if anchor.high == anchor.low or anchor.close == anchor.open:
        return None
    m0 = (anchor.low + anchor.high) / 2
    spec = _BULLISH if anchor.close > anchor.open else _BEARISH
    levels = {"M0": m0, "Mx": anchor.high, "Mn": anchor.low}
    for number, (side, ratio) in enumerate(spec, start=1):
        base = anchor.high if side == "high" else anchor.low
        levels[f"Tx{number}"] = m0 + (base - m0) * ratio
    return levels


def anchor_for(minute_start: datetime, daily: Sequence[Candle]) -> Candle | None:
    """The latest COMPLETED daily candle that closed at or before the minute began."""
    done = [c for c in daily if c.is_complete and c.close_time <= minute_start]
    return max(done, key=lambda c: c.open_time, default=None)


def fibo_view(minute_candles: Sequence[Candle], daily: Sequence[Candle]) -> FiboView:
    """The fibo_levels direction on the last closed one-minute candle."""
    runs = contiguous_runs([c for c in minute_candles if c.is_complete])
    if not runs:
        return FiboView("INSUFFICIENT_DATA", None, "no complete one-minute candle yet")
    last = runs[-1][-1]
    anchor = anchor_for(last.open_time, daily)
    if anchor is None:
        return FiboView("INSUFFICIENT_DATA", None,
                        "needs one complete UTC day of recorded seconds before the last minute")
    levels = levels_for(anchor)
    if levels is None:
        reason = ("zero-range anchor day: no level defined"
                  if anchor.high == anchor.low else "doji anchor day: no Tx level defined")
        return FiboView("AVAILABLE", Direction.NEUTRAL.value, reason)
    band = ZONE_TOLERANCE * (anchor.high - anchor.low)
    buys = [name for name, v in levels.items()
            if last.low <= v + band and last.close >= v + band]
    sells = [name for name, v in levels.items()
             if last.high >= v - band and last.close <= v - band]
    touched = tuple(buys + sells)
    if buys and sells:
        return FiboView("AVAILABLE", Direction.NEUTRAL.value,
                        "levels disagree on the last minute", touched)
    if buys:
        return FiboView("AVAILABLE", Direction.BUY.value, None, touched)
    if sells:
        return FiboView("AVAILABLE", Direction.SELL.value, None, touched)
    return FiboView("AVAILABLE", Direction.NEUTRAL.value, "no level reacted on the last minute")
