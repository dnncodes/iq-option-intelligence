"""Reconnect rule: only a session that stayed live long enough counts as healthy."""

from app.market.reconnect import CircuitBreaker, CircuitState, record_session_end

HEALTHY = 60.0


def test_short_live_session_is_a_failure_and_keeps_the_attempt_count():
    breaker = CircuitBreaker(max_failures=8)
    attempt = record_session_end(breaker, attempt=3, live_seconds=2.0, healthy_seconds=HEALTHY)
    assert attempt == 3          # backoff keeps growing from here
    assert breaker.failures == 1


def test_flapping_feed_opens_the_breaker_instead_of_retrying_forever():
    breaker = CircuitBreaker(max_failures=8)
    attempt = 0
    for _ in range(8):
        # Connects, then drops after 2 seconds, every time.
        attempt = record_session_end(breaker, attempt + 1, 2.0, HEALTHY)
    assert breaker.state == CircuitState.OPEN


def test_healthy_session_resets_attempts_and_the_breaker():
    breaker = CircuitBreaker(max_failures=8)
    for _ in range(5):
        record_session_end(breaker, 1, 2.0, HEALTHY)
    attempt = record_session_end(breaker, 5, live_seconds=HEALTHY, healthy_seconds=HEALTHY)
    assert attempt == 0
    assert breaker.failures == 0
    assert breaker.state == CircuitState.CLOSED


def test_session_that_never_went_live_is_a_failure():
    breaker = CircuitBreaker(max_failures=2)
    record_session_end(breaker, 1, 0.0, HEALTHY)
    record_session_end(breaker, 2, 0.0, HEALTHY)
    assert breaker.state == CircuitState.OPEN
