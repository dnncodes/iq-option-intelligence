import pytest

from app.evaluation.outcomes import Outcome, Signal, label
from app.evaluation.stats import (
    breakeven_win_rate,
    embargoed_split,
    meets_sample_floor,
    summarise,
    wilson_interval,
)
from app.market.candles import SecondBar


def bar(second, o, c):
    return SecondBar(active_id=1861, second=second, open=o, high=max(o, c), low=min(o, c),
                     close=c, volume=None, phase="closed")


# Signal closed at second 100. Entry = open of 101. Expiry 2 s -> close of 103.
BARS = {
    101: bar(101, 1.00, 1.00),
    102: bar(102, 1.00, 1.00),
    103: bar(103, 1.00, 1.01),
}


def test_buy_wins_when_exit_is_above_entry():
    r = label(Signal(100, "BUY"), BARS, 2)
    assert r.outcome is Outcome.WIN


def test_sell_loses_when_exit_is_above_entry():
    r = label(Signal(100, "SELL"), BARS, 2)
    assert r.outcome is Outcome.LOSS


def test_equal_prices_are_a_tie_not_a_loss():
    bars = {101: bar(101, 1.0, 1.0), 103: bar(103, 1.0, 1.0)}
    assert label(Signal(100, "BUY"), bars, 2).outcome is Outcome.TIE


def test_missing_bar_is_unresolved_never_filled():
    bars = {101: bar(101, 1.0, 1.0)}  # no bar at 103
    assert label(Signal(100, "BUY"), bars, 2).outcome is Outcome.UNRESOLVED


def test_signal_direction_is_validated():
    with pytest.raises(ValueError):
        Signal(100, "HOLD")


def test_wilson_interval_matches_known_value():
    low, high = wilson_interval(50, 100)
    assert low == pytest.approx(0.4038, abs=1e-3)
    assert high == pytest.approx(0.5962, abs=1e-3)


def test_wilson_interval_zero_wins_has_nonzero_upper_bound():
    low, high = wilson_interval(0, 10)
    assert low == 0.0
    assert high == pytest.approx(0.2775, abs=1e-3)


def test_breakeven_for_85_percent_payout():
    assert breakeven_win_rate(0.85) == pytest.approx(0.5405, abs=1e-4)


def test_summary_counts_by_expiry_only():
    results = [
        label(Signal(100, "BUY"), BARS, 2),   # WIN
        label(Signal(100, "SELL"), BARS, 2),  # LOSS
        label(Signal(100, "BUY"), BARS, 9),   # UNRESOLVED at another expiry
    ]
    s = summarise(results, 2)
    assert (s.wins, s.losses, s.ties, s.unresolved) == (1, 1, 0, 0)
    assert s.win_rate == 0.5


def test_small_samples_are_not_reported_as_rates():
    s = summarise([label(Signal(100, "BUY"), BARS, 2)], 2)
    assert not meets_sample_floor(s, minimum=200)


def test_embargoed_split_drops_test_items_near_the_cutoff():
    items = list(range(10))
    train, test = embargoed_split(items, key=lambda x: x, train_fraction=0.5, embargo_seconds=2)
    assert train == [0, 1, 2, 3, 4]
    assert test == [7, 8, 9]


def test_split_rejects_bad_fraction():
    with pytest.raises(ValueError):
        embargoed_split([1, 2], key=lambda x: x, train_fraction=1.0, embargo_seconds=0)
