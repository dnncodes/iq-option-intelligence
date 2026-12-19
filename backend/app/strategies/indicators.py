"""Indicators used by the strategy sources, as pure functions over lists.

Definitions follow the sources where they state one:
- crossover(a, b) at bar i: a[i-1] <= b[i-1] and a[i] > b[i]   (King, strategy 3)
- crossunder(a, b) at bar i: a[i-1] >= b[i-1] and a[i] < b[i]
- EMA seed (owner decision): the simple average of the first n values, then the standard
  recursion with alpha = 2 / (n + 1). Values before the seed are None.
- SMA: the mean of the last n values. None before the first full window.

A value of None means "not yet defined". No function here fills a gap or guesses a value.
"""

from __future__ import annotations

from collections.abc import Sequence


def sma(values: Sequence[float], n: int) -> list[float | None]:
    if n <= 0:
        raise ValueError("period must be positive")
    out: list[float | None] = [None] * len(values)
    window = 0.0
    for i, v in enumerate(values):
        window += v
        if i >= n:
            window -= values[i - n]
        if i >= n - 1:
            out[i] = window / n
    return out


def ema(values: Sequence[float], n: int) -> list[float | None]:
    if n <= 0:
        raise ValueError("period must be positive")
    out: list[float | None] = [None] * len(values)
    if len(values) < n:
        return out
    alpha = 2.0 / (n + 1)
    seed = sum(values[:n]) / n
    out[n - 1] = seed
    prev = seed
    for i in range(n, len(values)):
        prev = alpha * values[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def crossover(a: Sequence[float | None], b: Sequence[float | None], i: int) -> bool:
    """a crosses above b at bar i, as the King source defines it. False when undefined."""
    if i < 1 or None in (a[i - 1], b[i - 1], a[i], b[i]):
        return False
    return a[i - 1] <= b[i - 1] and a[i] > b[i]  # type: ignore[operator]


def crossunder(a: Sequence[float | None], b: Sequence[float | None], i: int) -> bool:
    """a crosses below b at bar i, as the King source defines it. False when undefined."""
    if i < 1 or None in (a[i - 1], b[i - 1], a[i], b[i]):
        return False
    return a[i - 1] >= b[i - 1] and a[i] < b[i]  # type: ignore[operator]
