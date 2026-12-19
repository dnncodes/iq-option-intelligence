from app.contracts.models import Direction
from app.strategies import strategy_5
from app.strategies.families import OHLC


def test_count_of_nine_is_a_sell_setup_event_with_no_direction():
    bars = [OHLC(open=c, high=c, low=c, close=c) for c in [float(i + 1) for i in range(14)]]
    out = strategy_5.evaluate(bars)
    # Rising closes: the up count starts at bar 4 and reaches 9 at bar 12.
    assert out["td_setup_sell"] == [(12, Direction.NEUTRAL)]
    assert out["td_setup_buy"] == []


def test_no_buy_or_sell_direction_is_ever_produced():
    closes = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0,
              3.0, 2.0, 1.0]
    bars = [OHLC(open=c, high=c, low=c, close=c) for c in closes]
    for hits in strategy_5.evaluate(bars).values():
        assert all(direction is Direction.NEUTRAL for _, direction in hits)


def test_short_series_has_no_setups():
    bars = [OHLC(open=1.0, high=1.0, low=1.0, close=1.0)] * 4
    assert all(hits == [] for hits in strategy_5.evaluate(bars).values())
