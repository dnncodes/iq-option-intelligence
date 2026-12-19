"""Expected value per unit staked, which needs a verified payout ratio.

The payout is not verified (docs/provider-verification.md), so QUALITY.payout_ratio is None and
nothing here runs. It refuses to produce a number rather than assume one.
"""

from __future__ import annotations


def expected_value_per_unit(win_rate: float, payout_ratio: float | None) -> float:
    """E[profit per unit staked] = p * payout - (1 - p) * 1 for a binary contract."""
    if payout_ratio is None:
        raise ValueError("payout_ratio is not verified; expected value is not computed")
    if payout_ratio <= 0:
        raise ValueError("payout_ratio must be positive")
    if not 0 <= win_rate <= 1:
        raise ValueError("win_rate must be between 0 and 1")
    return win_rate * payout_ratio - (1 - win_rate)
