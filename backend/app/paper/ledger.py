"""Pure paper-account rules: stake sizing, profit and loss, and summary statistics.

No database or clock here, so every rule can be tested directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.evaluation.stats import wilson_interval

# Same floor the dashboard and history page use before a win rate is shown as validated.
MIN_DECIDED_FOR_RATE = 200

MIN_STAKE = 1.0


def stake_for(balance: float, percent: float) -> float:
    """Stake as a percentage of the current balance, rounded to cents, never above the balance.

    A balance too small for the minimum stake yields 0.0, and the trader then opens nothing.
    """
    if balance <= 0 or percent <= 0:
        return 0.0
    stake = round(balance * percent / 100.0, 2)
    if stake < MIN_STAKE:
        return 0.0
    return min(stake, round(balance, 2))


def pnl_for(outcome: str, stake: float, payout: float) -> float:
    """Profit or loss for one settled trade. A win returns stake*payout; a loss loses the stake.

    A tie or an unresolved trade returns the stake, so its profit and loss is zero.
    """
    if outcome == "WIN":
        return round(stake * payout, 2)
    if outcome == "LOSS":
        return round(-stake, 2)
    if outcome in ("TIE", "UNRESOLVED"):
        return 0.0
    raise ValueError(f"unknown outcome: {outcome!r}")


@dataclass(frozen=True)
class Totals:
    open: int
    wins: int
    losses: int
    ties: int
    unresolved: int
    pnl: float


def summarise(totals: Totals) -> dict[str, Any]:
    """Counts and the win rate on decided trades, with a 95% interval and a validation flag."""
    decided = totals.wins + totals.losses
    interval = wilson_interval(totals.wins, decided) if decided else None
    return {
        "open": totals.open,
        "settled": totals.wins + totals.losses + totals.ties + totals.unresolved,
        "wins": totals.wins,
        "losses": totals.losses,
        "ties": totals.ties,
        "unresolved": totals.unresolved,
        "decided": decided,
        "win_rate": totals.wins / decided if decided else None,
        "interval": list(interval) if interval else None,
        "validated": decided >= MIN_DECIDED_FOR_RATE,
        "pnl": round(totals.pnl, 2),
    }
