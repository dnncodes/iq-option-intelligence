import random
from datetime import UTC, datetime, timedelta

from app.contracts.models import Candle, Direction
from app.evaluation.replay import strategy_1_signals
from app.strategies.strategy_1 import MIN_CANDLES, crossover_direction

BASE = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def candles(closes, skip=()):
    out = []
    for i, c in enumerate(closes):
        if i in skip:
            continue
        t = BASE + timedelta(minutes=i)
        out.append(Candle(instrument_id=1861, timeframe="M1", open_time=t,
                          close_time=t + timedelta(minutes=1), open=c, high=c + 0.01,
                          low=c - 0.01, close=c, is_complete=True, source="test"))
    return out


def random_walk(n, seed):
    rng = random.Random(seed)  # noqa: S311 - synthetic test data, not security
    price, out = 1.0, []
    for _ in range(n):
        price += rng.uniform(-0.002, 0.002)
        out.append(round(price, 6))
    return out


def test_window_of_minimum_length_matches_full_history():
    # Local 39-candle window must give the same direction as full history, every minute.
    closes = random_walk(300, seed=7)
    for k in range(MIN_CANDLES - 1, len(closes)):
        local = crossover_direction(closes[k + 1 - MIN_CANDLES : k + 1])
        full = crossover_direction(closes[: k + 1])
        assert local == full, f"mismatch at minute {k}"


def test_signals_are_produced_for_a_random_walk():
    signals = strategy_1_signals(candles(random_walk(300, seed=7)))
    assert len(signals) > 0
    assert {s.direction for s in signals} <= {Direction.BUY.value, Direction.SELL.value}


def test_no_signal_is_computed_across_a_gap():
    # A decision at candle k uses candles k-38..k. Missing candle 150 must block k in 150..188.
    closes = random_walk(300, seed=7)
    gap_free = strategy_1_signals(candles(closes))
    with_gap = strategy_1_signals(candles(closes, skip={150}))
    blocked = set(range(150, 150 + MIN_CANDLES))
    for s in with_gap:
        decision = (s.second + 1 - int(BASE.timestamp())) // 60 - 1
        assert decision not in blocked
    assert len(with_gap) < len(gap_free)
