import pytest

from app.evaluation.multiplicity import (
    benjamini_hochberg,
    holm,
    holm_adjusted,
    one_sided_binomial_p,
)
from app.evaluation.profit import expected_value_per_unit


def test_holm_rejects_in_step_down_order():
    # Classic example: m = 4, alpha = 0.05 thresholds 0.0125, 0.01667, 0.025, 0.05.
    p = {"a": 0.01, "b": 0.02, "c": 0.03, "d": 0.20}
    assert holm(p, 0.05) == {"a": True, "b": False, "c": False, "d": False}


def test_holm_stops_at_the_first_failure():
    p = {"a": 0.001, "b": 0.5, "c": 0.0499}
    # 0.0499 is below 0.05 uncorrected but not below 0.05/2 at rank 2, so it is not rejected.
    assert holm(p, 0.05)["c"] is False


def test_holm_adjusted_is_monotone_and_capped():
    p = {"a": 0.01, "b": 0.02, "c": 0.9}
    adj = holm_adjusted(p)
    assert adj["a"] == pytest.approx(0.03)
    assert adj["b"] == pytest.approx(0.04)
    assert adj["c"] == pytest.approx(0.9)
    # The cap: (m - rank) * p can exceed 1, and the adjusted value must stay at 1.
    assert holm_adjusted({"x": 0.6, "y": 0.7})["x"] == 1.0


def test_benjamini_hochberg_is_less_strict_than_holm():
    p = {"a": 0.01, "b": 0.02, "c": 0.03, "d": 0.20}
    bh = benjamini_hochberg(p, 0.05)
    h = holm(p, 0.05)
    assert sum(bh.values()) >= sum(h.values())


def test_one_sided_p_is_half_at_the_null_centre_and_small_for_strong_rates():
    assert one_sided_binomial_p(5000, 10000) == pytest.approx(0.5, abs=0.01)
    assert one_sided_binomial_p(5400, 10000) < 1e-9


def test_expected_value_refuses_without_a_verified_payout():
    with pytest.raises(ValueError):
        expected_value_per_unit(0.55, None)


def test_expected_value_formula_when_payout_is_supplied():
    # p * payout - (1 - p): 0.5 * 0.8 - 0.5 = -0.1
    assert expected_value_per_unit(0.5, 0.8) == pytest.approx(-0.1)
