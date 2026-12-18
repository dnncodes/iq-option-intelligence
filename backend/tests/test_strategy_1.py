import pytest

from app.contracts.models import Direction
from app.strategies.strategy_1 import MIN_CANDLES, crossover_direction, sma, wma


def test_sma_known_values():
    assert sma([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]
    assert sma([5, 6], 1) == [5, 6]


def test_wma_weights_newest_most():
    # weights 1,2,3 over (1,2,3): (1*1 + 2*2 + 3*3) / 6 = 14/6
    out = wma([1.0, 2.0, 3.0], 3)
    assert out[:2] == [None, None]
    assert out[2] == pytest.approx(14 / 6)


def test_wma_none_propagates():
    out = wma([None, 1.0, 2.0], 2)
    assert out[1] is None  # the window at index 1 contains the None
    assert out[2] == pytest.approx((1.0 * 1 + 2.0 * 2) / 3)


def test_too_little_history_is_unavailable():
    assert crossover_direction([1.0] * (MIN_CANDLES - 1)) is Direction.UNAVAILABLE


def test_buy_crossover_on_a_hand_checked_sequence():
    # 40 bars at 10, 10 bars at 20 (diff decays below its signal), then one bar at 40.
    # Hand check, last bar: last 34 closes sum to 470, slow SMA = 13.82, fast = 40,
    # diff = 26.18. Previous bar diff = 7.06 < previous signal 7.45, and the
    # current signal is 13.63 < 26.18, so the crossover is BUY.
    closes = [10.0] * 40 + [20.0] * 10 + [40.0]
    assert crossover_direction(closes) is Direction.BUY


def test_sell_crossover_on_a_hand_checked_sequence():
    # Mirror image: 40 bars at 20, 10 bars at 10, then one bar at 0 gives SELL.
    closes = [20.0] * 40 + [10.0] * 10 + [0.0]
    assert crossover_direction(closes) is Direction.SELL


def test_flat_series_is_neutral():
    # Equal diff and signal give no crossover in either direction.
    assert crossover_direction([10.0] * 80) is Direction.NEUTRAL


def test_no_crossover_on_steady_rise_is_neutral():
    closes = [float(i) for i in range(120)]
    assert crossover_direction(closes) is Direction.NEUTRAL
