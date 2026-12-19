import pytest

from app.strategies.indicators import crossover, crossunder, ema, sma


def test_sma_is_the_mean_of_the_last_n_values():
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]


def test_ema_is_seeded_with_the_simple_average_of_the_first_n():
    out = ema([1, 2, 3, 4, 5], 3)
    assert out[:2] == [None, None]
    assert out[2] == 2.0  # seed = mean(1, 2, 3)
    alpha = 2 / 4
    assert out[3] == pytest.approx(alpha * 4 + (1 - alpha) * 2.0)


def test_ema_warm_up_is_exactly_n_minus_one_bars():
    out = ema([float(i) for i in range(10)], 4)
    assert sum(v is None for v in out) == 3


def test_ema_is_empty_of_values_when_series_is_shorter_than_the_period():
    assert ema([1.0, 2.0], 5) == [None, None]


def test_periods_must_be_positive():
    with pytest.raises(ValueError):
        sma([1.0], 0)
    with pytest.raises(ValueError):
        ema([1.0], 0)


def test_crossover_matches_the_source_definition():
    a = [1.0, 1.0, 2.0]
    b = [1.5, 1.5, 1.5]
    assert crossover(a, b, 2)  # a[1] = 1.0 <= 1.5 and a[2] = 2.0 > 1.5
    assert not crossover(a, b, 1)


def test_crossover_is_false_when_any_value_is_undefined():
    assert not crossover([None, 2.0], [1.0, 1.0], 1)


def test_crossunder_matches_the_source_definition():
    a = [2.0, 2.0, 1.0]
    b = [1.5, 1.5, 1.5]
    assert crossunder(a, b, 2)  # a[1] = 2.0 >= 1.5 and a[2] = 1.0 < 1.5
    assert not crossunder(a, b, 1)
