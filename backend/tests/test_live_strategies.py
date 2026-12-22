"""Live view of strategies 3-7: last closed minute only, proposed families never voted."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.contracts.models import Candle, Direction
from app.strategies import live
from app.strategies.live import LIVE_MODULES, last_minute_direction

T0 = 1_800_000_000 // 60 * 60


def _candles(n: int, start: int = T0) -> list[Candle]:
    out = []
    for k in range(n):
        o = 1.1 + 0.0001 * k
        out.append(Candle(instrument_id=1861, timeframe="M1",
                          open_time=datetime.fromtimestamp(start + 60 * k, tz=UTC),
                          close_time=datetime.fromtimestamp(start + 60 * k + 60, tz=UTC),
                          open=o, high=o + 0.0002, low=o - 0.0002, close=o + 0.00005,
                          volume=1.0, is_complete=True, source="test"))
    return out


def _fake(hits_by_family: dict, proposed=(), min_bars=2):
    """A stand-in family module whose evaluate returns fixed hits."""
    def evaluate(bars, times=None):
        return {f: list(h) for f, h in hits_by_family.items()}
    return SimpleNamespace(FAMILIES=tuple(hits_by_family), PROPOSED_FAMILIES=tuple(proposed),
                           MIN_BARS=min_bars, evaluate=evaluate)


@pytest.fixture
def fake(monkeypatch):
    def install(module):
        monkeypatch.setitem(LIVE_MODULES, "strategy_3", module)
        return "strategy_3"
    return install


def test_insufficient_history_reports_the_minutes_needed(fake):
    sid = fake(_fake({"a": []}, min_bars=10))
    view = last_minute_direction(_candles(4), sid)
    assert view.status == "INSUFFICIENT_DATA"
    assert "needs 10" in view.reason and "has 4" in view.reason


def test_only_the_last_run_counts(fake):
    sid = fake(_fake({"a": []}, min_bars=2))
    gap = _candles(3) + _candles(2, start=T0 + 60 * 60)  # a gap separates two runs
    assert last_minute_direction(gap, sid).status == "AVAILABLE"
    assert last_minute_direction(_candles(3) + _candles(1, start=T0 + 3600), sid
                                 ).status == "INSUFFICIENT_DATA"


def test_buy_on_the_last_minute_is_buy(fake):
    sid = fake(_fake({"a": [(4, Direction.BUY)]}))
    view = last_minute_direction(_candles(5), sid)
    assert (view.status, view.direction, view.fired) == ("AVAILABLE", "BUY", ("a",))


def test_sell_on_the_last_minute_is_sell(fake):
    sid = fake(_fake({"a": [(4, Direction.SELL)]}))
    assert last_minute_direction(_candles(5), sid).direction == "SELL"


def test_hits_on_earlier_minutes_are_ignored(fake):
    sid = fake(_fake({"a": [(1, Direction.BUY), (2, Direction.SELL)]}))
    view = last_minute_direction(_candles(5), sid)
    assert view.direction == "NEUTRAL"
    assert view.reason == "no family fired on the last minute"


def test_buy_and_sell_on_the_same_minute_is_a_conflict_not_a_direction(fake):
    sid = fake(_fake({"a": [(4, Direction.BUY)], "b": [(4, Direction.SELL)]}))
    view = last_minute_direction(_candles(5), sid)
    assert view.direction == "NEUTRAL"
    assert view.reason == "families disagree on the last minute"
    assert set(view.fired) == {"a", "b"}


def test_proposed_families_never_vote(fake):
    sid = fake(_fake({"keep": [], "proposed": [(4, Direction.SELL)]}, proposed=("proposed",)))
    view = last_minute_direction(_candles(5), sid)
    assert view.direction == "NEUTRAL"
    assert view.fired == ()


def test_neutral_events_never_count_as_a_direction(fake):
    sid = fake(_fake({"event": [(4, Direction.NEUTRAL)]}))
    assert last_minute_direction(_candles(5), sid).direction == "NEUTRAL"


def test_real_modules_are_registered_for_3_to_7():
    assert sorted(LIVE_MODULES) == [f"strategy_{i}" for i in range(3, 8)]
    assert live.LIVE_MODULES["strategy_5"].PROPOSED_FAMILIES == (
        "td_reversal_sell", "td_reversal_buy")


def test_real_module_runs_on_contiguous_candles_without_error():
    for sid in LIVE_MODULES:
        view = last_minute_direction(_candles(120), sid)
        assert view.status in ("AVAILABLE", "INSUFFICIENT_DATA")


def test_a_partial_minute_is_never_evaluated(fake):
    # The BUY the rule raises on the fifth minute must not count: that minute is only partly built.
    sid = fake(_fake({"a": [(4, Direction.BUY)]}))
    candles = _candles(5)
    partial = candles[-1].model_copy(update={"is_complete": False})
    view = last_minute_direction(candles[:-1] + [partial], sid)
    assert view.status == "AVAILABLE"
    assert view.direction == "NEUTRAL"
    assert view.fired == ()
