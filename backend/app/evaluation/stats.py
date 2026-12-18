"""Statistics for signal results: confidence intervals, summaries, embargoed splits."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import TypeVar

from app.evaluation.outcomes import Labelled, Outcome

Z_95 = 1.959963984540054
T = TypeVar("T")


def wilson_interval(wins: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """95% Wilson score interval for a proportion (better than the normal approximation at small n)."""
    if n <= 0:
        raise ValueError("n must be positive")
    if not 0 <= wins <= n:
        raise ValueError("wins must be between 0 and n")
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def breakeven_win_rate(payout_ratio: float) -> float:
    """Win rate needed to break even, for a payout of `payout_ratio` per unit staked (e.g. 0.85)."""
    if payout_ratio <= 0:
        raise ValueError("payout_ratio must be positive")
    return 1 / (1 + payout_ratio)


@dataclass(frozen=True)
class Summary:
    expiry_seconds: int
    wins: int = 0
    losses: int = 0
    ties: int = 0
    unresolved: int = 0
    notes: tuple[str, ...] = field(default=())

    @property
    def decided(self) -> int:
        return self.wins + self.losses

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.decided if self.decided else None

    def interval(self) -> tuple[float, float] | None:
        return wilson_interval(self.wins, self.decided) if self.decided else None


def summarise(results: Iterable[Labelled], expiry_seconds: int) -> Summary:
    wins = losses = ties = unresolved = 0
    for r in results:
        if r.expiry_seconds != expiry_seconds:
            continue
        if r.outcome is Outcome.WIN:
            wins += 1
        elif r.outcome is Outcome.LOSS:
            losses += 1
        elif r.outcome is Outcome.TIE:
            ties += 1
        else:
            unresolved += 1
    return Summary(expiry_seconds, wins, losses, ties, unresolved)


def meets_sample_floor(summary: Summary, minimum: int = 200) -> bool:
    """A result below the sample floor is reported as insufficient, never as a rate."""
    return summary.decided >= minimum


def embargoed_split(
    items: Sequence[T],
    key: Callable[[T], int],
    train_fraction: float,
    embargo_seconds: int,
) -> tuple[list[T], list[T]]:
    """Split by time: first `train_fraction` of the timeline trains, the rest tests.

    Test items whose key lies within `embargo_seconds` of the cutoff are dropped, so
    a trade whose entry or expiry overlaps training data is not evaluated.
    """
    if not 0 < train_fraction < 1:
        raise ValueError("train_fraction must be between 0 and 1")
    if embargo_seconds < 0:
        raise ValueError("embargo_seconds must not be negative")
    ordered = sorted(items, key=key)
    if not ordered:
        return [], []
    cut_index = int(len(ordered) * train_fraction)
    cutoff = key(ordered[cut_index]) if cut_index < len(ordered) else key(ordered[-1]) + 1
    train = [x for x in ordered if key(x) < cutoff]
    test = [x for x in ordered if key(x) >= cutoff + embargo_seconds]
    return train, test
