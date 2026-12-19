"""Parameter search for Strategy 1, scored on the TRAINING period only.

Rules fixed before any result is seen:
- Candidates: a small grid around the source periods (no wider search).
- A candidate must have at least MIN_DECIDED decided trades on train at SCORE_EXPIRY.
- The winner has the highest LOWER 95% bound of its train win rate. The bound
  penalises small samples; the point estimate is never used for selection.
- The winner is scored on the test period once. The number of candidates tried is
  reported next to it, so the test result is read with the multiple-testing cost in mind.
"""

from __future__ import annotations

import itertools
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from app.evaluation.defaults import QUALITY
from app.evaluation.replay import Params, Report, prepare, run_prepared
from app.evaluation.stats import Summary

GRID_FAST = (1, 2, 3)
GRID_SLOW = (21, 34, 55)
GRID_SIGNAL = (3, 5, 8)
SCORE_EXPIRY = QUALITY.score_expiry_seconds
MIN_DECIDED = QUALITY.min_decided


def candidates() -> list[Params]:
    return [
        Params(fast=f, slow=s, signal=g)
        for f, s, g in itertools.product(GRID_FAST, GRID_SLOW, GRID_SIGNAL)
        if f < s
    ]


def select(train: Mapping[Params, Summary]) -> Params | None:
    """Best train candidate by lower confidence bound. None if no candidate is eligible."""
    eligible = [
        (p, s) for p, s in train.items() if s.decided >= MIN_DECIDED and s.interval() is not None
    ]
    if not eligible:
        return None
    best_lower = max(s.interval()[0] for _, s in eligible)  # type: ignore[index]
    winners = sorted(
        (p for p, s in eligible if s.interval()[0] == best_lower),  # type: ignore[index]
        key=lambda p: (p.fast, p.slow, p.signal),
    )
    return winners[0]  # deterministic tie-break


@dataclass(frozen=True)
class OptimisationResult:
    tried: int
    chosen: Params | None
    chosen_train: Summary | None
    chosen_test: Summary | None


def optimise(conn: sqlite3.Connection, active_id: int) -> OptimisationResult:
    cands = candidates()
    prepared = prepare(conn, active_id)  # one load, shared by every candidate
    train_scores: dict[Params, Summary] = {}
    reports: dict[Params, Report] = {}
    for p in cands:
        report = run_prepared(prepared, params=p)
        reports[p] = report
        train_scores[p] = report.train[SCORE_EXPIRY]
    chosen = select(train_scores)
    if chosen is None:
        return OptimisationResult(len(cands), None, None, None)
    # The test summary is read only after the choice is made.
    return OptimisationResult(
        tried=len(cands),
        chosen=chosen,
        chosen_train=train_scores[chosen],
        chosen_test=reports[chosen].test[SCORE_EXPIRY],
    )
