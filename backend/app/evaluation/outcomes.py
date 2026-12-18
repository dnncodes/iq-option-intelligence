"""Label signals with an outcome at a fixed expiry.

Convention (documented, not tuned):
- A signal is a CLOSED bar at second `s` with a direction.
- Entry is the OPEN of the next one-second bar, `s + 1`.
- Expiry is the CLOSE of the bar at `s + 1 + expiry_seconds`.
- BUY wins when exit > entry; SELL wins when exit < entry.
- Equal prices are a TIE and are excluded from the win rate.
- A missing bar at either end is UNRESOLVED. Gaps are never filled.

This is an approximation of a broker's expiry rule. Broker rules (candle-aligned
expiry, payout, rounding) must be confirmed before any result is quoted.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from app.market.candles import SecondBar

ALLOWED_DIRECTIONS = frozenset({"BUY", "SELL"})


class Outcome(StrEnum):
    WIN = "WIN"
    LOSS = "LOSS"
    TIE = "TIE"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True)
class Signal:
    second: int
    direction: str

    def __post_init__(self) -> None:
        if self.direction not in ALLOWED_DIRECTIONS:
            raise ValueError(f"direction must be BUY or SELL, got {self.direction!r}")


@dataclass(frozen=True)
class Labelled:
    signal: Signal
    expiry_seconds: int
    outcome: Outcome


def label(
    signal: Signal,
    bars: Mapping[int, SecondBar],
    expiry_seconds: int,
) -> Labelled:
    if expiry_seconds <= 0:
        raise ValueError("expiry_seconds must be positive")
    entry_bar = bars.get(signal.second + 1)
    exit_bar = bars.get(signal.second + 1 + expiry_seconds)
    if entry_bar is None or exit_bar is None:
        return Labelled(signal, expiry_seconds, Outcome.UNRESOLVED)
    entry, exit_price = entry_bar.open, exit_bar.close
    if exit_price == entry:
        return Labelled(signal, expiry_seconds, Outcome.TIE)
    price_went_up = exit_price > entry
    won = price_went_up if signal.direction == "BUY" else not price_went_up
    return Labelled(signal, expiry_seconds, Outcome.WIN if won else Outcome.LOSS)
