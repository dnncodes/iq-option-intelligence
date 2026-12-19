from app.contracts.models import Direction
from app.strategies import strategy_5
from app.strategies.families import OHLC


def _bars(closes):
    return [OHLC(open=c, high=c, low=c, close=c) for c in closes]


def test_count_of_nine_is_a_sell_setup_event_with_no_direction():
    out = strategy_5.evaluate(_bars([float(i + 1) for i in range(14)]))
    assert out["td_setup_sell"] == [(12, Direction.NEUTRAL)]
    assert out["td_setup_buy"] == []


def test_source_setup_events_never_carry_a_direction():
    closes = [float(i) for i in range(1, 11)] + [float(i) for i in range(9, 0, -1)]
    out = strategy_5.evaluate(_bars(closes))
    for family in strategy_5.EVENT_FAMILIES:
        assert all(direction is Direction.NEUTRAL for _, direction in out[family])


def test_candidate_reversal_is_opposite_to_the_setup_it_follows():
    closes = [float(i) for i in range(1, 15)]  # up-count of 9 completes at bar 12
    out = strategy_5.evaluate(_bars(closes))
    assert out["td_reversal_sell"] == [(12, Direction.SELL)]
    assert out["td_reversal_buy"] == []


def test_short_series_has_no_setups():
    assert all(hits == [] for hits in strategy_5.evaluate(_bars([1.0] * 4)).values())
