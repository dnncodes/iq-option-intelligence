"""Strategy 1: moving-average crossover (EvertonScript logic).

Source logic (translated from the supplied template):
    fast   = SMA(source, 1)
    slow   = SMA(source, 34)
    diff   = fast - slow
    signal = WMA(diff, 5)
    BUY    when diff crosses up through signal   (diff > signal and prev diff < prev signal)
    SELL   when diff crosses down through signal (diff < signal and prev diff > prev signal)

The template's second assignment of each condition overrides the first, so
only the simpler crossover is used. The `not (...)` clauses in the first
assignment are therefore not part of the effective rule.

Decisions are taken on CLOSED candles only. The caller must pass a series that
excludes the candle still forming.

The price source (`inputs[MaValue]` in the template) is a parameter here. The
template's list of source titles was not supplied, so no default is claimed.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.contracts.models import Direction

FAST_PERIOD = 1
SLOW_PERIOD = 34
SIGNAL_PERIOD = 5

# Minimum closed candles needed: slow SMA needs SLOW values, the signal WMA needs
# SIGNAL diff values, and the crossover needs one previous signal value.
MIN_CANDLES = SLOW_PERIOD + SIGNAL_PERIOD


def sma(values: Sequence[float], period: int) -> list[float | None]:
    """Simple moving average. None until `period` values are available."""
    out: list[float | None] = []
    for i in range(len(values)):
        if i + 1 < period:
            out.append(None)
        else:
            window = values[i + 1 - period : i + 1]
            out.append(sum(window) / period)
    return out


def wma(values: Sequence[float | None], period: int) -> list[float | None]:
    """Linearly weighted moving average; the newest value has the largest weight."""
    weights = list(range(1, period + 1))
    denom = sum(weights)
    out: list[float | None] = []
    for i in range(len(values)):
        if i + 1 < period:
            out.append(None)
            continue
        window = values[i + 1 - period : i + 1]
        if any(v is None for v in window):
            out.append(None)
        else:
            out.append(sum(w * v for w, v in zip(weights, window, strict=True)) / denom)  # type: ignore[operator]
    return out


def crossover_direction(
    closes: Sequence[float],
    fast: int = FAST_PERIOD,
    slow: int = SLOW_PERIOD,
    signal: int = SIGNAL_PERIOD,
) -> Direction:
    """Direction for the last closed candle in `closes`.

    `closes` must already be the chosen price source, with the forming candle
    excluded. Returns UNAVAILABLE when there is not enough history.
    """
    if len(closes) < slow + signal:
        return Direction.UNAVAILABLE
    fast_ma = sma(closes, fast)
    slow_ma = sma(closes, slow)
    diff: list[float | None] = [
        None if f is None or s is None else f - s for f, s in zip(fast_ma, slow_ma, strict=True)
    ]
    sig = wma(diff, signal)
    d_now, d_prev = diff[-1], diff[-2]
    s_now, s_prev = sig[-1], sig[-2]
    if None in (d_now, d_prev, s_now, s_prev):
        return Direction.UNAVAILABLE
    assert d_now is not None and d_prev is not None and s_now is not None and s_prev is not None
    if d_now > s_now and d_prev < s_prev:
        return Direction.BUY
    if d_now < s_now and d_prev > s_prev:
        return Direction.SELL
    return Direction.NEUTRAL
