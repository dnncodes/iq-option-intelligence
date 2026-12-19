from datetime import UTC, datetime, timedelta

from app.contracts.models import Candle
from app.evaluation.family_replay import contiguous_runs, family_report

BASE = datetime(2026, 12, 14, 0, 0, tzinfo=UTC)  # a Monday, 00:00 UTC; minute-aligned


def _candle(i, o, h, lo, c):
    opened = BASE + timedelta(minutes=i)
    return Candle(
        instrument_id=1, timeframe="M1", open_time=opened,
        close_time=opened + timedelta(seconds=60), open=o, high=h, low=lo, close=c,
        volume=1.0, is_complete=True, source="test",
    )


def test_gap_splits_the_run_so_no_indicator_crosses_it():
    candles = [_candle(i, 1.0, 1.0, 1.0, 1.0) for i in range(5)]
    candles += [_candle(i, 1.0, 1.0, 1.0, 1.0) for i in range(10, 15)]
    runs = contiguous_runs(candles)
    assert [len(r) for r in runs] == [5, 5]


def test_too_short_history_gives_no_signals_and_no_labels():
    candles = [_candle(i, 1.0, 1.0, 1.0, 1.0) for i in range(3)]
    reports = family_report(candles, "strategy_4")
    assert all(r.fired == 0 and r.labelled == [] for r in reports.values())


def test_strategy_5_setups_are_counted_but_never_labelled():
    # Rising closes give a sell-side setup at count 9; it must count but not be labelled.
    closes = [float(i + 1) for i in range(40)]
    candles = [_candle(i, c, c, c, c) for i, c in enumerate(closes)]
    reports = family_report(candles, "strategy_5")
    setup = reports["td_setup_sell"]
    assert setup.fired >= 1
    assert setup.labelled == []
    assert setup.signals == 0
