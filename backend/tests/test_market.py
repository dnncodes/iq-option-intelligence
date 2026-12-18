import random

import pytest

from app.market.events import BoundedEventQueue, DuplicateFilter, RawTick, is_valid_tick
from app.market.reconnect import BackoffPolicy, CircuitBreaker, CircuitState


def _policy(seed=1):
    # Seeded PRNG for reproducible jitter in tests; not used for security.
    return BackoffPolicy(base_seconds=1.0, max_seconds=30.0, rng=random.Random(seed))  # noqa: S311


def test_backoff_delay_is_bounded_by_ceiling():
    policy = _policy()
    for attempt in range(1, 20):
        ceiling = min(30.0, 1.0 * 2.0 ** (attempt - 1))
        assert 0.0 <= policy.delay_for(attempt) <= ceiling


def test_backoff_rejects_invalid_bounds():
    with pytest.raises(ValueError):
        BackoffPolicy(base_seconds=5.0, max_seconds=1.0)


def test_backoff_attempt_must_be_positive():
    with pytest.raises(ValueError):
        _policy().delay_for(0)


def test_circuit_opens_after_consecutive_failures_and_closes_on_success():
    breaker = CircuitBreaker(max_failures=3)
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state == CircuitState.CLOSED
    breaker.record_failure()
    assert breaker.state == CircuitState.OPEN
    breaker.record_success()
    assert breaker.state == CircuitState.CLOSED
    assert breaker.failures == 0


def test_invalid_ticks_are_rejected():
    assert not is_valid_tick(RawTick(instrument_id=1, timestamp_ms=1, price=float("nan")))
    assert not is_valid_tick(RawTick(instrument_id=1, timestamp_ms=1, price=-1.0))
    assert not is_valid_tick(RawTick(instrument_id=0, timestamp_ms=1, price=1.0))
    assert is_valid_tick(RawTick(instrument_id=1, timestamp_ms=1, price=1.0))


async def test_queue_counts_invalid_and_enqueues_valid():
    queue = BoundedEventQueue(maxsize=10)
    assert await queue.put(RawTick(1, 1000, float("inf"))) is False
    assert await queue.put(RawTick(1, 1000, 1.23)) is True
    assert queue.dropped_invalid == 1
    assert queue.depth == 1


async def test_queue_applies_backpressure_when_full():
    import asyncio

    queue = BoundedEventQueue(maxsize=1)
    await queue.put(RawTick(1, 1000, 1.0))
    blocked = asyncio.create_task(queue.put(RawTick(1, 2000, 1.1)))
    await asyncio.sleep(0.01)
    assert not blocked.done()  # waits rather than dropping
    await queue.get()
    assert await blocked is True
    assert queue.depth == 1


def test_duplicate_filter_drops_repeats_and_out_of_order():
    dup = DuplicateFilter()
    assert dup.is_new(RawTick(1, 1000, 1.0))
    assert not dup.is_new(RawTick(1, 1000, 1.0))
    assert not dup.is_new(RawTick(1, 900, 1.0))
    assert dup.is_new(RawTick(1, 1001, 1.0))
    assert dup.is_new(RawTick(2, 500, 1.0))  # independent per instrument
