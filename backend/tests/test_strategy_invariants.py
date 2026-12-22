"""Invariants every strategy family must hold: no lookahead, determinism, safe inputs, coverage."""

from __future__ import annotations

import math
import random

import pytest

from app.contracts.models import Direction
from app.dashboard import MIN_COVERAGE, STRATEGY_GROUP, _telemetry, consensus
from app.strategies import strategy_3, strategy_4, strategy_5, strategy_6, strategy_7
from app.strategies.families import OHLC
from app.strategies.indicators import sma

MODULES = (strategy_3, strategy_4, strategy_5, strategy_6, strategy_7)
T0 = 1_800_000_000 // 300 * 300  # aligned to a 5-minute bucket, so strategy 7's filter applies


def _walk(n: int, seed: int) -> tuple[list[OHLC], list[int]]:
    """A deterministic random walk of closed one-minute candles, including flat and gap-like bars."""
    rng = random.Random(seed)  # noqa: S311 - seeded test data, not security
    price = 1.1
    bars = []
    for _ in range(n):
        o = price
        c = o + rng.uniform(-0.0008, 0.0008)
        if rng.random() < 0.1:
            c = o  # a flat bar (zero body)
        hi = max(o, c) + rng.uniform(0, 0.0004)
        lo = min(o, c) - rng.uniform(0, 0.0004)
        bars.append(OHLC(open=o, high=hi, low=lo, close=c))
        price = c
    return bars, [T0 + 60 * k for k in range(n)]


def _hits(out) -> dict[str, list[tuple[int, Direction]]]:
    return {f: list(h) for f, h in out.items()}


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__.rsplit(".", 1)[-1])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_no_lookahead_appending_bars_never_changes_earlier_signals(module, seed):
    bars, times = _walk(160, seed)
    full = _hits(module.evaluate(bars, times))
    for cut in (30, 75, 120):
        prefix = _hits(module.evaluate(bars[:cut], times[:cut]))
        for family, hits in prefix.items():
            kept = [(i, d) for i, d in full[family] if i < cut]
            assert hits == kept, f"{module.__name__} {family} changed when bars were cut at {cut}"


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__.rsplit(".", 1)[-1])
def test_evaluation_is_deterministic(module):
    bars, times = _walk(160, 9)
    assert _hits(module.evaluate(bars, times)) == _hits(module.evaluate(bars, times))


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__.rsplit(".", 1)[-1])
def test_empty_and_short_inputs_yield_no_signals(module):
    for n in (0, 1):
        bars, times = _walk(n, 4)
        assert all(not hits for hits in module.evaluate(bars, times).values())


def test_strategy_7_refuses_to_guess_without_times():
    bars, _ = _walk(20, 5)
    with pytest.raises(ValueError, match="open time"):
        strategy_7.evaluate(bars, None)


def test_sma_matches_a_naive_reference():
    values = [float(v) for v in range(1, 40)]
    got = sma(values, 5)
    for i in range(len(values)):
        if i < 4:
            assert got[i] is None
        else:
            assert math.isclose(got[i], sum(values[i - 4:i + 1]) / 5, rel_tol=0, abs_tol=1e-12)


def test_sma_rejects_a_non_positive_period():
    with pytest.raises(ValueError):
        sma([1.0, 2.0], 0)


@pytest.mark.parametrize("kwargs", [
    {"open": math.nan, "high": 1.1, "low": 1.0, "close": 1.05},
    {"open": 1.0, "high": math.inf, "low": 0.9, "close": 1.0},
    {"open": -1.0, "high": 1.0, "low": -2.0, "close": 0.5},
    {"open": 1.0, "high": 1.0, "low": 1.2, "close": 1.0},  # low above high
    {"open": 1.0, "high": 1.05, "low": 0.99, "close": 1.1},  # close above high
])
def test_ohlc_rejects_impossible_bars(kwargs):
    with pytest.raises(ValueError):
        OHLC(**kwargs)


def test_ohlc_accepts_a_consistent_bar():
    assert OHLC(open=1.0, high=1.1, low=0.9, close=1.05).green


def _strategy(sid: str, direction: str | None) -> dict:
    status = "AVAILABLE" if direction else "INSUFFICIENT_DATA"
    return {"strategy_id": sid, "status": status, "direction": direction,
            **_telemetry(sid, direction)}


def test_consensus_is_withheld_below_the_coverage_floor():
    votes = [_strategy(f"strategy_{i}", "BUY") for i in range(1, 6)]  # five available, two missing
    votes += [_strategy("strategy_6", None), _strategy("strategy_7", None)]
    result = consensus(votes, 5)
    assert result["state"] == "NO_CONSENSUS"
    assert result["direction"] is None
    assert result["available"] == 5 < MIN_COVERAGE
    assert "needed" in result["reason"]


def test_consensus_reports_at_full_coverage_with_the_group_score_sum():
    votes = [_strategy(f"strategy_{i}", "BUY") for i in (1, 3, 4, 5, 6, 7)]
    votes += [_strategy("strategy_2", None)]
    result = consensus(votes, 3)
    assert result["state"] == "CONSENSUS" and result["direction"] == "BUY"
    assert result["score_sum"] == 4  # ma_cross, king, engulfing, td_count: one vote each
    assert result["groups"]["engulfing"] == "BUY"


def test_the_engulfing_cluster_casts_one_vote_not_three():
    votes = [_strategy(f"strategy_{i}", "BUY") for i in (1, 3, 4, 6, 7)]
    votes += [_strategy("strategy_5", "NEUTRAL")]
    result = consensus(votes, 3)
    assert result["buy"] == 3  # ma_cross, king and engulfing, each once
    assert result["state"] == "CONSENSUS"


def test_a_split_engulfing_cluster_is_neutral_inside_the_group():
    votes = [_strategy("strategy_4", "BUY"), _strategy("strategy_6", "SELL"),
             _strategy("strategy_7", "SELL")]
    votes += [_strategy(f"strategy_{i}", "BUY") for i in (1, 3)]
    votes += [_strategy("strategy_5", "NEUTRAL")]
    result = consensus(votes, 3)
    assert result["groups"]["engulfing"] == "SELL"  # majority inside the group
    assert result["buy"] == 2 and result["sell"] == 1


def test_telemetry_carries_score_weight_group_and_proposed_flag():
    for sid, group in STRATEGY_GROUP.items():
        t = _telemetry(sid, "SELL")
        assert t == {"group": group, "weight": 1.0, "score": -1, "proposed": False}
    assert _telemetry("strategy_2", None) == {
        "group": "fibo_levels", "weight": 1.0, "score": None, "proposed": False}
