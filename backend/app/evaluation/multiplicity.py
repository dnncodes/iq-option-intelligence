"""Multiple-testing control for family admission.

Each family is one hypothesis: "its win rate is above 0.5". Testing many families at once inflates
false discoveries, so admission is decided with a family-wise error rate control.

- one_sided_binomial_p: one-sided p-value for H1: p > 0.5, by the normal approximation with
  continuity correction. Valid for the sample sizes gated by QUALITY.min_decided (>= 200).
- holm: Holm step-down procedure. Controls the family-wise error rate at `alpha` for any
  dependence structure between the tests, and is uniformly more powerful than plain Bonferroni.
- benjamini_hochberg: false discovery rate control, reported alongside Holm for transparency.
"""

from __future__ import annotations

import math
from collections.abc import Mapping


def one_sided_binomial_p(wins: int, n: int) -> float:
    """P(X >= wins) under p = 0.5, via normal approximation with continuity correction."""
    if n <= 0:
        raise ValueError("n must be positive")
    if not 0 <= wins <= n:
        raise ValueError("wins must be between 0 and n")
    z = (wins - 0.5 - n / 2) / math.sqrt(n / 4)
    return 0.5 * math.erfc(z / math.sqrt(2))


def holm(p_values: Mapping[str, float], alpha: float) -> dict[str, bool]:
    """Holm step-down: True for each hypothesis rejected at family-wise level `alpha`."""
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    m = len(p_values)
    order = sorted(p_values, key=lambda k: p_values[k])
    decisions = {k: False for k in p_values}
    for rank, key in enumerate(order):
        if p_values[key] <= alpha / (m - rank):
            decisions[key] = True
        else:
            break  # once one fails, every larger p-value fails too
    return decisions


def holm_adjusted(p_values: Mapping[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values (monotone step-down)."""
    m = len(p_values)
    order = sorted(p_values, key=lambda k: p_values[k])
    adjusted: dict[str, float] = {}
    running = 0.0
    for rank, key in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[key]))
        adjusted[key] = running
    return adjusted


def benjamini_hochberg(p_values: Mapping[str, float], q: float) -> dict[str, bool]:
    """Benjamini-Hochberg: True for each hypothesis rejected at false discovery rate `q`."""
    if not 0 < q < 1:
        raise ValueError("q must be between 0 and 1")
    m = len(p_values)
    order = sorted(p_values, key=lambda k: p_values[k])
    cutoff_rank = 0
    for rank, key in enumerate(order, start=1):
        if p_values[key] <= q * rank / m:
            cutoff_rank = rank
    rejected = {k: False for k in p_values}
    for key in order[:cutoff_rank]:
        rejected[key] = True
    return rejected
