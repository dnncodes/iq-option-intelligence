from datetime import UTC, datetime, timedelta

from app.contracts.models import Candle
from app.evaluation.minute_replay import (
    MINUTE,
    label_minutes,
    labelled_for,
    prepare,
    split_summaries,
)
from app.evaluation.outcomes import Outcome, Signal
from app.evaluation.replay import SOURCE_PARAMS

T0 = 1797609600  # a minute boundary


def candle(i: int, price_open: float, price_close: float) -> Candle:
    opened = datetime.fromtimestamp(T0 + i * MINUTE, tz=UTC)
    return Candle(
        instrument_id=1861,
        timeframe="M1",
        open_time=opened,
        close_time=opened + timedelta(seconds=MINUTE),
        open=price_open,
        high=max(price_open, price_close),
        low=min(price_open, price_close),
        close=price_close,
        volume=1.0,
        is_complete=True,
        source="test",
    )


def test_buy_wins_when_exit_is_above_entry():
    decision = T0
    opens = {decision + MINUTE: 1.00}
    closes = {decision + 2 * MINUTE: 1.10}
    assert label_minutes(Signal(decision + 59, "BUY"), decision, opens, closes, 2).outcome is Outcome.WIN


def test_sell_wins_when_exit_is_below_entry():
    decision = T0
    opens = {decision + MINUTE: 1.00}
    closes = {decision + 3 * MINUTE: 0.90}
    assert label_minutes(Signal(decision + 59, "SELL"), decision, opens, closes, 3).outcome is Outcome.WIN


def test_buy_loses_when_exit_is_below_entry():
    decision = T0
    opens = {decision + MINUTE: 1.00}
    closes = {decision + 5 * MINUTE: 0.99}
    assert label_minutes(Signal(decision + 59, "BUY"), decision, opens, closes, 5).outcome is Outcome.LOSS


def test_equal_prices_are_a_tie():
    decision = T0
    opens = {decision + MINUTE: 1.00}
    closes = {decision + 2 * MINUTE: 1.00}
    assert label_minutes(Signal(decision + 59, "BUY"), decision, opens, closes, 2).outcome is Outcome.TIE


def test_missing_entry_or_exit_is_unresolved_never_filled():
    decision = T0
    signal = Signal(decision + 59, "BUY")
    assert label_minutes(signal, decision, {}, {decision + 2 * MINUTE: 1.1}, 2).outcome is Outcome.UNRESOLVED
    assert label_minutes(signal, decision, {decision + MINUTE: 1.0}, {}, 2).outcome is Outcome.UNRESOLVED


def test_expiry_reads_the_candle_that_closes_n_minutes_later():
    # A 2-minute expiry must use the close of the candle two minutes after the decision candle,
    # not the one-minute candle that follows it.
    decision = T0
    opens = {decision + MINUTE: 1.00}
    closes = {decision + MINUTE: 9.99, decision + 2 * MINUTE: 1.10}
    assert label_minutes(Signal(decision + 59, "BUY"), decision, opens, closes, 2).outcome is Outcome.WIN


def test_signal_at_the_end_of_data_is_unresolved_and_does_not_look_ahead():
    # Hand-checked BUY on the last bar of the Strategy 1 test sequence (see test_strategy_1.py).
    closes = [10.0] * 40 + [20.0] * 10 + [40.0]
    candles = [candle(i, c, c) for i, c in enumerate(closes)]
    prepared = prepare(candles)
    labelled = labelled_for(prepared, prepared_params(), 2)
    assert labelled, "the hand-checked BUY should be reported"
    decision_open, lab = labelled[-1]
    assert decision_open == T0 + (len(closes) - 1) * MINUTE
    assert lab.outcome is Outcome.UNRESOLVED


def test_split_without_candles_is_empty():
    prepared = prepare([])
    result = split_summaries(prepared, prepared_params())
    assert all(s.decided == 0 for s in result.train.values())
    assert all(s.decided == 0 for s in result.test.values())


def prepared_params():
    return SOURCE_PARAMS
