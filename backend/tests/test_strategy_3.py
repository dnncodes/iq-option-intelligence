from app.contracts.models import Direction
from app.strategies import strategy_3
from app.strategies.families import OHLC
from app.strategies.indicators import crossover, crossunder, ema, sma

FLAT = OHLC(open=1.0, high=1.0, low=1.0, close=1.0)


def bar(o, c):
    return OHLC(open=o, high=max(o, c), low=min(o, c), close=c)


def test_pattern_buy_fires_on_the_red_green_green_run_above_the_sma():
    bars = [FLAT] * 19 + [bar(1.0, 0.9), bar(1.0, 1.1), bar(1.0, 1.2), bar(1.0, 1.5)]
    out = strategy_3.evaluate(bars)
    assert out["pattern_buy"] == [(22, Direction.BUY)]
    assert out["pattern_sell"] == []


def test_pattern_sell_is_the_mirror_image():
    bars = [FLAT] * 19 + [bar(1.0, 1.1), bar(1.0, 0.9), bar(1.0, 0.8), bar(1.0, 0.5)]
    out = strategy_3.evaluate(bars)
    assert out["pattern_sell"] == [(22, Direction.SELL)]
    assert out["pattern_buy"] == []


def test_pattern_does_not_fire_when_close_is_on_the_wrong_side_of_the_sma():
    bars = [FLAT] * 19 + [bar(1.0, 0.9), bar(1.0, 1.1), bar(1.0, 1.2), bar(1.0, 0.5)]
    assert strategy_3.evaluate(bars)["pattern_buy"] == []


def test_no_signal_before_the_sma_is_defined():
    bars = [FLAT] * 19 + [bar(1.0, 0.9), bar(1.0, 1.1), bar(1.0, 1.2), bar(1.0, 1.5)]
    out = strategy_3.evaluate(bars[:20])
    assert all(hits == [] for hits in out.values())


def test_crossover_families_agree_with_the_indicator_definitions():
    # A falling then rising series makes the 5-bar EMA cross the 21-bar SMA in both directions.
    closes = [1.0] * 25 + [0.8] * 10 + [1.4] * 12
    bars = [bar(c, c) for c in closes]
    out = strategy_3.evaluate(bars)
    sma_v, ema_v = sma(closes, 21), ema(closes, 5)
    expected_buy = [i for i in range(len(closes)) if crossover(ema_v, sma_v, i)]
    expected_sell = [i for i in range(len(closes)) if crossunder(ema_v, sma_v, i)]
    assert [i for i, _ in out["crossover_buy"]] == expected_buy
    assert [i for i, _ in out["crossover_sell"]] == expected_sell
    assert expected_buy, "the fixture should produce at least one upward crossover"
    assert expected_sell, "the fixture should produce at least one downward crossover"


def test_flat_market_is_neutral():
    assert all(hits == [] for hits in strategy_3.evaluate([FLAT] * 40).values())
