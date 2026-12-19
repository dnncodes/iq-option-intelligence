from app.contracts.models import Direction
from app.strategies import strategy_6
from app.strategies.families import OHLC


def test_buy_engulfing_as_written_in_the_source():
    red = OHLC(open=1.2, high=1.2, low=1.0, close=1.0)
    green = OHLC(open=0.98, high=1.25, low=0.98, close=1.25)
    out = strategy_6.evaluate([red, green])
    assert out["engulfing_buy"] == [(1, Direction.BUY)]
    assert out["engulfing_sell"] == []


def test_sell_engulfing_is_the_mirror_image():
    green = OHLC(open=1.0, high=1.2, low=1.0, close=1.2)
    red = OHLC(open=1.25, high=1.25, low=0.98, close=0.98)
    out = strategy_6.evaluate([green, red])
    assert out["engulfing_sell"] == [(1, Direction.SELL)]


def test_needs_the_previous_close_at_or_above_the_current_open():
    red = OHLC(open=1.2, high=1.2, low=1.0, close=1.0)
    green = OHLC(open=1.01, high=1.25, low=1.01, close=1.25)  # open above the previous close
    assert strategy_6.evaluate([red, green])["engulfing_buy"] == []
