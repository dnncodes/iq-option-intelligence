from app.evaluation.optimise import (
    GRID_FAST,
    GRID_SIGNAL,
    GRID_SLOW,
    MIN_DECIDED,
    candidates,
    select,
)
from app.evaluation.replay import Params
from app.evaluation.stats import Summary


def summary(wins, losses):
    return Summary(180, wins=wins, losses=losses)


def test_grid_has_no_fast_not_below_slow_and_is_fixed_size():
    cands = candidates()
    assert all(p.fast < p.slow for p in cands)
    assert len(cands) == len(GRID_FAST) * len(GRID_SLOW) * len(GRID_SIGNAL)


def test_select_ignores_candidates_below_sample_floor():
    small = {Params(1, 21, 3): summary(MIN_DECIDED - 1, 0)}  # perfect but too few trades
    assert select(small) is None


def test_select_uses_lower_bound_not_point_estimate():
    # Both have a point rate of 0.6. The larger sample has the higher lower bound.
    big = Params(1, 21, 3)
    tiny = Params(2, 21, 3)
    scores = {
        big: summary(600, 400),
        tiny: summary(int(MIN_DECIDED * 0.6), MIN_DECIDED - int(MIN_DECIDED * 0.6)),
    }
    assert select(scores) == big


def test_select_is_deterministic_on_ties():
    a, b = Params(1, 21, 3), Params(1, 34, 3)
    scores = {a: summary(300, 200), b: summary(300, 200)}
    assert select(scores) == a
