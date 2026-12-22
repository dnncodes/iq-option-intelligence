"""FIBO REI DAS BINARIAS (strategy 2): levels, anchor selection, doji and zero-range abstention,
reaction rule, no-lookahead, and the five-group consensus."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.contracts.models import Candle
from app.dashboard import (
    STATUS_AVAILABLE,
    STATUS_INSUFFICIENT,
    STRATEGY_GROUP,
    consensus,
    fibo_status,
)
from app.strategies.fibo_levels import anchor_for, fibo_view, levels_for

DAY = datetime(2026, 12, 1, tzinfo=UTC)  # a UTC day starts here; its anchor is the day before
MINUTE = DAY + timedelta(hours=10)  # the minute being judged, well inside `DAY`


def _candle(timeframe: str, start: datetime, o: float, h: float, low: float, c: float,
            complete: bool = True) -> Candle:
    span = timedelta(seconds={"M1": 60, "D1": 86_400}[timeframe])
    return Candle(instrument_id=1861, timeframe=timeframe, open_time=start, close_time=start + span,
                  open=o, high=h, low=low, close=c, volume=1.0, is_complete=complete,
                  source="test")


def _anchor(o: float, h: float, low: float, c: float, complete: bool = True) -> Candle:
    return _candle("D1", DAY - timedelta(days=1), o, h, low, c, complete)


def _minute(o: float, h: float, low: float, c: float) -> Candle:
    return _candle("M1", MINUTE, o, h, low, c)


# -- level formulas (Lua fibo_points) ---------------------------------------------------------

def test_bullish_anchor_levels_follow_the_lua_formulas():
    lv = levels_for(_anchor(95, 110, 90, 105))  # close > open, M0 = 100
    assert lv["M0"] == pytest.approx(100) and lv["Mx"] == 110 and lv["Mn"] == 90
    assert lv["Tx1"] == pytest.approx(105.3)   # M0 + (high - M0) * 0.53
    assert lv["Tx2"] == pytest.approx(102.36)  # M0 + (high - M0) * 0.236
    assert lv["Tx3"] == pytest.approx(93.82)   # M0 + (low - M0) * 0.618
    assert lv["Tx4"] == pytest.approx(97.64)   # M0 + (low - M0) * 0.236


def test_bearish_anchor_levels_follow_the_lua_formulas():
    lv = levels_for(_anchor(105, 110, 90, 95))  # close < open
    assert lv["Tx1"] == pytest.approx(102.36)  # (high - M0) * 0.236
    assert lv["Tx2"] == pytest.approx(106.18)  # (high - M0) * 0.618
    assert lv["Tx3"] == pytest.approx(97.64)   # (low - M0) * 0.236
    assert lv["Tx4"] == pytest.approx(94.7)    # (low - M0) * 0.53


def test_a_doji_anchor_defines_no_level_and_abstains():
    assert levels_for(_anchor(100, 110, 90, 100)) is None
    view = fibo_view([_minute(100, 101, 99, 100)], [_anchor(100, 110, 90, 100)])
    assert view.status == STATUS_AVAILABLE and view.direction == "NEUTRAL"
    assert "doji" in view.reason


def test_a_zero_range_anchor_defines_no_level_and_abstains():
    assert levels_for(_anchor(100, 100, 100, 100)) is None
    view = fibo_view([_minute(100, 100, 100, 100)], [_anchor(100, 100, 100, 100)])
    assert view.direction == "NEUTRAL" and "zero-range" in view.reason


# -- anchor: completed candles only, never one that closes after the minute --------------------

def test_a_forming_anchor_is_never_used():
    view = fibo_view([_minute(91, 91.5, 90.2, 91)], [_anchor(95, 110, 90, 105, complete=False)])
    assert view.status == STATUS_INSUFFICIENT and "UTC day" in view.reason


def test_no_anchor_means_insufficient_data():
    assert fibo_view([_minute(91, 91.5, 90.2, 91)], []).status == STATUS_INSUFFICIENT


def test_strict_no_lookahead_only_the_completed_candle_before_the_minute_counts():
    closed_before = _anchor(95, 110, 90, 105)  # closes at DAY, before MINUTE
    closes_after = _candle("D1", DAY, 50, 200, 10, 150)  # closes at DAY + 1 day, after MINUTE
    chosen = anchor_for(MINUTE, [closes_after, closed_before])
    assert chosen is closed_before
    assert anchor_for(MINUTE, [closes_after]) is None
    assert anchor_for(DAY - timedelta(seconds=1), [closed_before]) is None


# -- reaction rule on the last closed minute ---------------------------------------------------

BULLISH = _anchor(95, 110, 90, 105)  # band = 0.02 * 20 = 0.4


def test_a_held_support_level_gives_buy():
    view = fibo_view([_minute(91, 91.5, 90.2, 91)], [BULLISH])  # low reaches Mn, closes above it
    assert view.direction == "BUY" and view.touched == ("Mn",)


def test_a_rejected_resistance_level_gives_sell():
    view = fibo_view([_minute(109, 110.1, 108, 108.9)], [BULLISH])  # high reaches Mx, closes below
    assert view.direction == "SELL" and "Mx" in view.touched


def test_levels_that_disagree_on_one_minute_give_neutral():
    view = fibo_view([_minute(100, 110.1, 90.2, 100)], [BULLISH])  # rejected at Mx and held at Mn
    assert view.direction == "NEUTRAL" and view.reason == "levels disagree on the last minute"


def test_a_quiet_minute_gives_neutral_with_a_reason():
    view = fibo_view([_minute(100, 101, 99, 100)], [BULLISH])
    assert view.direction == "NEUTRAL" and view.reason == "no level reacted on the last minute"


# -- dashboard status --------------------------------------------------------------------------

def test_status_needs_the_one_minute_timeframe():
    st = fibo_status([_minute(91, 91.5, 90.2, 91)], [BULLISH], "H1")
    assert st["status"] == STATUS_INSUFFICIENT and "M1" in st["reason"]


def test_status_reports_the_fibo_group_and_the_direction():
    st = fibo_status([_minute(91, 91.5, 90.2, 91)], [BULLISH], "M1")
    assert st["status"] == STATUS_AVAILABLE and st["direction"] == "BUY"
    assert st["group"] == "fibo_levels" and st["proposed"] is False


# -- integration: five independent groups and the threshold ------------------------------------

def test_the_seven_strategies_form_exactly_five_independent_groups():
    assert set(STRATEGY_GROUP.values()) == {
        "ma_cross", "fibo_levels", "king", "engulfing", "td_count"}
    assert STRATEGY_GROUP["strategy_2"] == "fibo_levels"
    assert STRATEGY_GROUP["strategy_1"] == "ma_cross"


def _vote(group: str, direction: str) -> dict:
    return {"status": "AVAILABLE", "group": group, "direction": direction}


def test_four_of_five_groups_trigger_a_consensus_at_the_default_threshold():
    votes = [_vote("ma_cross", "BUY"), _vote("fibo_levels", "BUY"), _vote("king", "BUY"),
             _vote("engulfing", "BUY"), _vote("td_count", "SELL"), _vote("td_count", "NEUTRAL")]
    result = consensus(votes, 4)
    assert result["state"] == "CONSENSUS" and result["direction"] == "BUY"


def test_three_groups_are_not_enough_at_the_default_threshold():
    votes = [_vote("ma_cross", "BUY"), _vote("fibo_levels", "BUY"), _vote("king", "BUY"),
             _vote("engulfing", "NEUTRAL"), _vote("td_count", "NEUTRAL"),
             _vote("td_count", "NEUTRAL")]
    assert consensus(votes, 4)["state"] == "NO_CONSENSUS"
    assert consensus(votes, 3)["state"] == "CONSENSUS"


def test_two_opposing_groups_veto_even_with_enough_agreement():
    votes = [_vote("ma_cross", "BUY"), _vote("fibo_levels", "BUY"), _vote("king", "BUY"),
             _vote("engulfing", "SELL"), _vote("td_count", "SELL"), _vote("td_count", "NEUTRAL")]
    assert consensus(votes, 3)["state"] == "NO_CONSENSUS"
