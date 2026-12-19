import random

from app.contracts.models import Direction
from app.strategies import strategy_2, strategy_7
from app.strategies.families import OHLC, closed_buckets
from app.strategies.strategy_2 import Indicators

T0 = 1797600000  # a multiple of 300 seconds
MINUTE = 60


def _fixture():
    """Two complete 5-minute buckets, then a signal bar at index 10."""
    bars = []
    # Bucket 0 (minutes 0-4): red, open 1.15, close 1.0.
    bars.append(OHLC(open=1.15, high=1.15, low=1.0, close=1.0))
    bars += [OHLC(open=1.1, high=1.1, low=1.1, close=1.1)] * 3
    bars.append(OHLC(open=1.05, high=1.05, low=1.0, close=1.0))
    # Bucket 1 (minutes 5-9): green, open 0.98, close 1.2. Minute 9 is red, open 1.3, close 1.2.
    bars.append(OHLC(open=0.98, high=0.98, low=0.98, close=0.98))
    bars += [OHLC(open=1.1, high=1.1, low=1.1, close=1.1)] * 3
    bars.append(OHLC(open=1.3, high=1.3, low=1.2, close=1.2))
    # Signal bar 10: green, open 1.15, close 1.35.
    bars.append(OHLC(open=1.15, high=1.35, low=1.15, close=1.35))
    times = [T0 + i * MINUTE for i in range(len(bars))]
    return bars, times


def test_double_engulfing_buy_on_the_fixture():
    bars, times = _fixture()
    out = strategy_7.evaluate(bars, times)
    assert out["double_engulfing_buy"] == [(10, Direction.BUY)]
    assert out["double_engulfing_sell"] == []


def test_filter_buckets_are_complete_only():
    bars, times = _fixture()
    buckets = closed_buckets(bars, times, 300)
    assert [b.last_index for b in buckets] == [4, 9]
    # A run with a missing minute in the second bucket produces only the first bucket.
    gap_bars = bars[:7] + bars[8:]
    gap_times = times[:7] + times[8:]
    assert [b.last_index for b in closed_buckets(gap_bars, gap_times, 300)] == [4]


def test_strategy_7_requires_bar_times():
    bars, _ = _fixture()
    try:
        strategy_7.evaluate(bars)
    except ValueError:
        return
    raise AssertionError("strategy 7 must refuse to run without times")


def _random_ohlc(rng, n):
    price = 1.0
    out = []
    for _ in range(n):
        o = price
        c = o + rng.uniform(-0.01, 0.01)
        h = max(o, c) + rng.uniform(0, 0.003)
        lo = min(o, c) - rng.uniform(0, 0.003)
        out.append(OHLC(open=o, high=h, low=lo, close=c))
        price = c
    return out


def test_double_engulfing_matches_strategy_2_on_random_series():
    """Two independent implementations of the same family must agree on every bar."""
    rng = random.Random(20261219)  # noqa: S311 - seeded test data, not a trading signal
    bars = _random_ohlc(rng, 400)
    times = [T0 + i * MINUTE for i in range(len(bars))]
    mine = {i for i, _ in strategy_7.evaluate(bars, times)["double_engulfing_buy"]}
    mine_sell = {i for i, _ in strategy_7.evaluate(bars, times)["double_engulfing_sell"]}

    s2_bars = [strategy_2.Bar(b.open, b.close) for b in bars]
    none = [None] * len(bars)
    buckets = closed_buckets(bars, times, 300)
    theirs, theirs_sell = set(), set()
    j = 0
    for i in range(len(bars)):
        while j < len(buckets) and buckets[j].last_index <= i:
            j += 1
        if j < 2:
            continue
        f2 = buckets[j - 2].bar
        f1 = buckets[j - 1].bar
        filter_bars = [strategy_2.Bar(f2.open, f2.close), strategy_2.Bar(f1.open, f1.close)]
        d = strategy_2.family_directions(s2_bars[: i + 1], Indicators(
            fast=none[: i + 1], slow=none[: i + 1], trend=none[: i + 1],
            macd=none[: i + 1], signal=none[: i + 1]), filter_bars)["double_engulfing"]
        if d is Direction.BUY:
            theirs.add(i)
        if d is Direction.SELL:
            theirs_sell.add(i)
    assert mine == theirs
    assert mine_sell == theirs_sell
