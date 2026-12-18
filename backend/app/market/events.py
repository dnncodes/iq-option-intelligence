"""Bounded event queue and validation for raw market events.

The queue is bounded so a slow consumer cannot grow memory without limit.
When full, the producer's put() waits; a drop is never silent: it is counted
and reported.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class RawTick:
    instrument_id: int
    timestamp_ms: int
    price: float


class BoundedEventQueue:
    def __init__(self, maxsize: int) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._queue: asyncio.Queue[RawTick] = asyncio.Queue(maxsize=maxsize)
        self.dropped_invalid = 0

    @property
    def depth(self) -> int:
        return self._queue.qsize()

    async def put(self, tick: RawTick) -> bool:
        """Validate, then enqueue. Returns False for rejected (invalid) ticks."""
        if not is_valid_tick(tick):
            self.dropped_invalid += 1
            return False
        await self._queue.put(tick)  # waits when full: backpressure, not loss
        return True

    async def get(self) -> RawTick:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()


def is_valid_tick(tick: RawTick) -> bool:
    return (
        tick.instrument_id >= 1
        and tick.timestamp_ms > 0
        and math.isfinite(tick.price)
        and tick.price > 0
    )


class DuplicateFilter:
    """Drops exact repeats of the last timestamp seen per instrument."""

    def __init__(self) -> None:
        self._last: dict[int, int] = {}

    def is_new(self, tick: RawTick) -> bool:
        last = self._last.get(tick.instrument_id)
        if last is not None and tick.timestamp_ms <= last:
            return False
        self._last[tick.instrument_id] = tick.timestamp_ms
        return True
