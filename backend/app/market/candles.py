"""Candle engine: one-second bars from the verified stream, aggregated to timeframes.

Rules:
- Duplicate frames for the same second overwrite the earlier one (the stream
  sends several updates per second, and the latest is kept).
- A missing second is never interpolated. Any timeframe bucket that contains a
  gap is marked incomplete.
- A timeframe candle is complete only when its bucket has closed and every
  second inside it was received.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime

from app.contracts.models import TIMEFRAME_SECONDS, Candle, Timeframe

SOURCE = "iq-candle-generated"


@dataclass(frozen=True)
class SecondBar:
    active_id: int
    second: int  # epoch seconds, start of the bar
    open: float
    high: float
    low: float
    close: float
    volume: float | None
    phase: str | None


def parse_candle_frame(msg: dict) -> SecondBar:
    """Validate a `candle-generated` msg (size 1) and return a SecondBar.

    Raises ValueError for anything that does not match the verified format.
    """
    if msg.get("size") != 1:
        raise ValueError("only size-1 (one-second) candles are supported")
    required = ("active_id", "from", "open", "close", "min", "max")
    missing = [k for k in required if k not in msg]
    if missing:
        raise ValueError(f"candle frame missing fields: {missing}")
    bar = SecondBar(
        active_id=int(msg["active_id"]),
        second=int(msg["from"]),
        open=float(msg["open"]),
        high=float(msg["max"]),
        low=float(msg["min"]),
        close=float(msg["close"]),
        volume=float(msg["volume"]) if msg.get("volume") is not None else None,
        phase=msg.get("phase"),
    )
    if not (bar.low <= min(bar.open, bar.close) and max(bar.open, bar.close) <= bar.high):
        raise ValueError("OHLC invariant violated in candle frame")
    if bar.low <= 0:
        raise ValueError("non-positive price in candle frame")
    return bar


class SecondBarStore:
    """Bounded per-instrument store of one-second bars, newest kept."""

    def __init__(self, max_seconds: int) -> None:
        if max_seconds < 60:
            raise ValueError("max_seconds must hold at least one minute")
        self._max = max_seconds
        self._bars: OrderedDict[int, SecondBar] = OrderedDict()
        self.duplicates_overwritten = 0

    def add(self, bar: SecondBar) -> None:
        if bar.second in self._bars:
            self.duplicates_overwritten += 1
            self._bars[bar.second] = bar
            self._bars.move_to_end(bar.second)
            return
        self._bars[bar.second] = bar
        self._bars.move_to_end(bar.second)
        while len(self._bars) > self._max:
            self._bars.popitem(last=False)

    def __len__(self) -> int:
        return len(self._bars)

    def get(self, second: int) -> SecondBar | None:
        return self._bars.get(second)

    def seconds(self) -> list[int]:
        return sorted(self._bars)


def aggregate(
    store: SecondBarStore,
    instrument_id: int,
    timeframe: Timeframe,
    now_second: int,
    min_coverage: int | None = None,
) -> list[Candle]:
    """Aggregate stored seconds into candles for closed buckets only.

    `now_second` is the current epoch second. A bucket is closed once its end
    is at or before `now_second`. The still-forming bucket is never returned.
    """
    span = TIMEFRAME_SECONDS[timeframe]
    bars = store.seconds()
    if not bars:
        return []
    first_bucket = (bars[0] // span) * span
    last_closed_end = (now_second // span) * span  # buckets ending at or before this are closed
    candles: list[Candle] = []
    bucket = first_bucket
    while bucket + span <= last_closed_end:
        members = [store.get(s) for s in range(bucket, bucket + span)]
        present = [b for b in members if b is not None]
        if present:
            # Strict (None): every second must be present. Otherwise at least min_coverage.
            complete = (len(present) == span if min_coverage is None
                        else len(present) >= min_coverage)
            # Candle maths over the seconds we actually have, in time order.
            ordered = sorted(present, key=lambda b: b.second)
            volumes = [b.volume for b in ordered if b.volume is not None]
            candles.append(
                Candle(
                    instrument_id=instrument_id,
                    timeframe=timeframe,
                    open_time=_utc(bucket),
                    close_time=_utc(bucket + span),
                    open=ordered[0].open,
                    high=max(b.high for b in ordered),
                    low=min(b.low for b in ordered),
                    close=ordered[-1].close,
                    volume=sum(volumes) if volumes and len(volumes) == len(ordered) else None,
                    is_complete=complete,
                    source=SOURCE,
                )
            )
        bucket += span
    return candles


def _utc(epoch_seconds: int) -> datetime:
    return datetime.fromtimestamp(epoch_seconds, tz=UTC)
