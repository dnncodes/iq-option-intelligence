"""Strategy 2 ("ASSALTANDO A IQ1") signal families, as pure functions.

Source: docs/strategies/source/strategy_2_assaltando_a_iq1.txt. Each family is a direct translation
of its condition in the source, evaluated on the last CLOSED bar.

NOT REGISTERED. Three decisions are still open (docs/strategies/strategy_2.md):
1. The averages and price sources. The source indexes lists that were not supplied, so the caller
   must supply the moving-average series. Nothing here chooses an average.
2. How the families combine into the one direction a registry slot reports.
3. Whether the filter timeframe bars are closed. The caller must pass closed filter bars only.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from app.contracts.models import Direction

FAMILIES = (
    "engulfing",
    "double_engulfing",
    "outside_bar",
    "macd_cross",
    "macd_zero_cross",
    "histogram_cross",
)


@dataclass(frozen=True)
class SourceDefaults:
    """The source's default input values, as written in its input() calls.

    The average selections are 1-based indices into the source's `averages.titles` list, which was
    not supplied. Index 2 is kept as the default, but its name is unknown, so these values alone
    cannot produce a moving average.
    """

    fast_period: int = 2
    slow_period: int = 8
    signal_period: int = 6
    trend_period: int = 200
    fast_average_index: int = 2
    slow_average_index: int = 2
    signal_average_index: int = 2  # the source wrongly reads Signal_period here; see review fix
    trend_average_index: int = 2
    filter_timeframe: str = "5m"  # filter_source[8] in the source's 1-based list
    check_timeframe: str = "1m"  # candle_time[6] in the source's 1-based list


SOURCE_DEFAULTS = SourceDefaults()


@dataclass(frozen=True)
class Bar:
    open: float
    close: float


@dataclass(frozen=True)
class Indicators:
    """Series aligned with the bars, oldest first. None where the average is not yet defined."""

    fast: Sequence[float | None]
    slow: Sequence[float | None]
    trend: Sequence[float | None]
    macd: Sequence[float | None]
    signal: Sequence[float | None]

    @cached_property
    def histo(self) -> list[float | None]:
        """Histogram = MACD - signal, as in the source (`histo = macd - signal`)."""
        pairs = zip(self.macd, self.signal, strict=True)
        return [None if m is None or s is None else m - s for m, s in pairs]


def _body(b: Bar) -> float:
    return abs(b.close - b.open)


def _all_defined(*values: float | None) -> bool:
    return all(v is not None for v in values)


def _dir(condition: bool, buy: bool) -> Direction:
    if not condition:
        return Direction.NEUTRAL
    return Direction.BUY if buy else Direction.SELL


def _engulfing(bars: Sequence[Bar], ind: Indicators, t: int, buy: bool) -> Direction:
    cur, prev = bars[t], bars[t - 1]
    fast, slow, trend = ind.fast[t], ind.slow[t], ind.trend[t]
    if not _all_defined(fast, slow, trend):
        return Direction.NEUTRAL
    assert fast is not None and slow is not None and trend is not None
    if buy:
        ok = (cur.close > cur.open and prev.close < prev.open and cur.close > fast
              and fast > slow and slow > trend and cur.close > prev.open
              and cur.open <= prev.close and _body(cur) > _body(prev))
    else:
        ok = (cur.close < cur.open and prev.close > prev.open and cur.close < fast
              and fast < slow and slow < trend and cur.close < prev.open
              and cur.open >= prev.close and _body(cur) > _body(prev))
    return _dir(ok, buy)


def _double_engulfing(
    bars: Sequence[Bar], filter_bars: Sequence[Bar], t: int, buy: bool
) -> Direction:
    """Current-timeframe engulfing AND an engulfing on the filter timeframe.

    filter_bars[-1] is the most recent closed filter bar (source offset 1); filter_bars[-2] is
    offset 2. The current-timeframe part has no moving-average condition.
    """
    if len(filter_bars) < 2:
        return Direction.NEUTRAL
    f1, f2 = filter_bars[-1], filter_bars[-2]
    cur, prev = bars[t], bars[t - 1]
    if buy:
        filt = (f1.close > f1.open and f2.close < f2.open and f1.close > f2.open
                and f1.open <= f2.close and _body(f1) > _body(f2))
        now = (cur.close > cur.open and prev.close < prev.open and cur.close > prev.open
               and cur.open <= prev.close and _body(cur) > _body(prev))
    else:
        filt = (f1.close < f1.open and f2.close > f2.open and f1.close < f2.open
                and f1.open >= f2.close and _body(f1) > _body(f2))
        now = (cur.close < cur.open and prev.close > prev.open and cur.close < prev.open
               and cur.open >= prev.close and _body(cur) > _body(prev))
    return _dir(filt and now, buy)


def _outside_bar(bars: Sequence[Bar], t: int, buy: bool) -> Direction:
    b3, b2, b1, b0 = bars[t - 3], bars[t - 2], bars[t - 1], bars[t]
    if buy:
        ok = (b3.open < b3.close and b2.open < b2.close and b1.open > b1.close
              and b1.close > b2.open and b1.open > b2.open and b0.open < b0.close)
    else:
        ok = (b3.open > b3.close and b2.open > b2.close and b1.open < b1.close
              and b1.close < b2.open and b1.open < b2.open and b0.open > b0.close)
    return _dir(ok, buy)


def _macd_cross(bars: Sequence[Bar], ind: Indicators, t: int, buy: bool) -> Direction:
    macd, sig = ind.macd, ind.signal
    if not _all_defined(macd[t], macd[t - 1], sig[t], sig[t - 1], ind.fast[t], ind.trend[t]):
        return Direction.NEUTRAL
    close = bars[t].close
    fast, trend = ind.fast[t], ind.trend[t]
    assert fast is not None and trend is not None
    m, m1, s, s1 = macd[t], macd[t - 1], sig[t], sig[t - 1]
    assert m is not None and m1 is not None and s is not None and s1 is not None
    if buy:
        ok = m > s and m1 < s1 and close > fast and fast > trend
    else:
        ok = m < s and m1 > s1 and close < fast and fast < trend
    return _dir(ok, buy)


def _macd_zero_cross(ind: Indicators, t: int, buy: bool) -> Direction:
    m, m1 = ind.macd[t], ind.macd[t - 1]
    if not _all_defined(m, m1):
        return Direction.NEUTRAL
    assert m is not None and m1 is not None
    ok = (m1 < 0 and m > 0) if buy else (m1 > 0 and m < 0)
    return _dir(ok, buy)


def _histogram_cross(ind: Indicators, t: int, buy: bool) -> Direction:
    histo = ind.histo
    now, prev = histo[t], histo[t - 1]
    if not _all_defined(now, prev):
        return Direction.NEUTRAL
    assert now is not None and prev is not None
    ok = (prev < 0 and now > 0) if buy else (prev > 0 and now < 0)
    return _dir(ok, buy)


MIN_BARS = 4  # the outside-bar family reads four closed bars


def family_directions(
    bars: Sequence[Bar],
    ind: Indicators,
    filter_bars: Sequence[Bar],
) -> dict[str, Direction]:
    """Each family's direction on the last closed bar of `bars`.

    Every family is reported separately. Combining them into one slot direction is a decision
    that is still open (see the module docstring). Returns NEUTRAL for every family when there is
    not enough history.

    Every indicator series must be aligned one value per bar. Mismatched lengths raise ValueError,
    because indexing by the last bar would otherwise read a value from the wrong candle.
    """
    for name, series in (
        ("fast", ind.fast),
        ("slow", ind.slow),
        ("trend", ind.trend),
        ("macd", ind.macd),
        ("signal", ind.signal),
    ):
        if len(series) != len(bars):
            raise ValueError(
                f"indicator series '{name}' has {len(series)} values for {len(bars)} bars"
            )
    if len(bars) < MIN_BARS:
        return {f: Direction.NEUTRAL for f in FAMILIES}
    t = len(bars) - 1
    # Each family's BUY and SELL conditions are mutually exclusive in the source (they require
    # opposite relations between open and close), so _choose never sees both fire.
    out: dict[str, Direction] = {}
    out["engulfing"] = _choose(
        _engulfing(bars, ind, t, True), _engulfing(bars, ind, t, False)
    )
    out["double_engulfing"] = _choose(
        _double_engulfing(bars, filter_bars, t, True),
        _double_engulfing(bars, filter_bars, t, False),
    )
    out["outside_bar"] = _choose(_outside_bar(bars, t, True), _outside_bar(bars, t, False))
    out["macd_cross"] = _choose(
        _macd_cross(bars, ind, t, True), _macd_cross(bars, ind, t, False)
    )
    out["macd_zero_cross"] = _choose(
        _macd_zero_cross(ind, t, True), _macd_zero_cross(ind, t, False)
    )
    out["histogram_cross"] = _choose(
        _histogram_cross(ind, t, True), _histogram_cross(ind, t, False)
    )
    return out


def _choose(buy_side: Direction, sell_side: Direction) -> Direction:
    """Return the side that fired. Both firing on one bar is impossible by construction."""
    if buy_side is Direction.BUY and sell_side is Direction.SELL:
        raise AssertionError("buy and sell both fired; the source conditions should exclude this")
    if buy_side is Direction.BUY:
        return Direction.BUY
    if sell_side is Direction.SELL:
        return Direction.SELL
    return Direction.NEUTRAL
