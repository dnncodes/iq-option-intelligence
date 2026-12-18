"""Reconnect policy: exponential backoff with full jitter and a circuit breaker.

Intervals are configured by the caller. No heartbeat or retry interval is
assumed to come from the provider protocol; those values must be verified
from observed traffic before they are used in production.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass
class BackoffPolicy:
    base_seconds: float = 1.0
    max_seconds: float = 60.0
    multiplier: float = 2.0
    max_attempts_before_open: int = 8
    rng: random.Random = field(default_factory=random.Random, repr=False)

    def __post_init__(self) -> None:
        if self.base_seconds <= 0 or self.max_seconds < self.base_seconds:
            raise ValueError("invalid backoff bounds")
        if self.multiplier < 1:
            raise ValueError("multiplier must be >= 1")

    def delay_for(self, attempt: int) -> float:
        """Full-jitter delay for the given 1-based attempt number."""
        if attempt < 1:
            raise ValueError("attempt starts at 1")
        ceiling = min(self.max_seconds, self.base_seconds * (self.multiplier ** (attempt - 1)))
        return self.rng.uniform(0.0, ceiling)


class CircuitState:
    CLOSED = "CLOSED"
    OPEN = "OPEN"


class CircuitBreaker:
    """Opens after N consecutive failures so a broken provider is not hammered."""

    def __init__(self, max_failures: int) -> None:
        if max_failures < 1:
            raise ValueError("max_failures must be >= 1")
        self._max = max_failures
        self._failures = 0
        self.state = CircuitState.CLOSED

    @property
    def failures(self) -> int:
        return self._failures

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self._max:
            self.state = CircuitState.OPEN

    def record_success(self) -> None:
        self._failures = 0
        self.state = CircuitState.CLOSED
