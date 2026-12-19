from app.contracts.models import Direction
from app.strategies import strategy_4, strategy_6
from app.strategies.families import OHLC

FLAT = OHLC(open=1.0, high=1.0, low=1.0, close=1.0)


def test_bull_engulfing_on_a_red_bar_then_a_green_bar_that_closes_above_its_high():
    red = OHLC(open=1.2, high=1.2, low=1.0, close=1.0)
    green = OHLC(open=0.98, high=1.25, low=0.98, close=1.25)
    out = strategy_4.evaluate([FLAT, FLAT, red, green])
    assert out["bull_engulfing"] == [(3, Direction.BUY)]
    assert out["bear_engulfing"] == []


def test_bear_engulfing_is_the_mirror_image():
    green = OHLC(open=1.0, high=1.2, low=1.0, close=1.2)
    red = OHLC(open=1.25, high=1.25, low=0.98, close=0.98)
    out = strategy_4.evaluate([FLAT, FLAT, green, red])
    assert out["bear_engulfing"] == [(3, Direction.SELL)]


def test_strategy_4_reads_two_bars_back_where_strategy_6_reads_one():
    # p2 closes at 1.0 (>= 0.98, so strategy 4 fires); p1 closes at 0.97 (< 0.98, so strategy 6
    # does not). The two families are therefore different rules.
    p2 = FLAT
    p1 = OHLC(open=1.2, high=1.2, low=0.97, close=0.97)
    c = OHLC(open=0.98, high=1.25, low=0.98, close=1.25)
    assert strategy_4.evaluate([p2, p1, c])["bull_engulfing"] == [(2, Direction.BUY)]
    assert strategy_6.evaluate([p2, p1, c])["engulfing_buy"] == []


def test_bull_up_needs_three_rising_conditions():
    b0 = OHLC(open=1.0, high=1.3, low=1.0, close=1.3)
    b1 = OHLC(open=1.0, high=1.2, low=1.0, close=1.2)
    b2 = OHLC(open=1.1, high=1.25, low=1.1, close=1.25)
    c = OHLC(open=1.2, high=1.3, low=1.2, close=1.3)
    out = strategy_4.evaluate([b0, b1, b2, c])
    assert out["bull_up"] == [(3, Direction.BUY)]
    assert out["bear_down"] == []


def test_flat_market_is_neutral():
    assert all(hits == [] for hits in strategy_4.evaluate([FLAT] * 10).values())
