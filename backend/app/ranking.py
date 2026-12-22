"""Rank simultaneous candidates and suppress duplicates, before anything is posted or recorded.

Ranking, best first: more agreeing groups, then fewer opposing groups, then the lower asset id so
the order is deterministic. The ATR/spread regime term is not included: no calibrated value
exists for it yet (see scripts/calibrate_phase2.py), so it is not guessed here.

Guards, applied in rank order:
- Cooldown: an asset that signalled less than `cooldown_seconds` ago is skipped.
- Currency exposure: a BUY on EURUSD is long EUR and short USD. A candidate is dropped when it
  would add exposure in the same direction as an already selected candidate on any currency.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    asset_id: int
    symbol: str  # six letters, e.g. EURUSD
    direction: str  # BUY or SELL
    agreeing_groups: int
    opposing_groups: int
    signal_second: int


def currencies(symbol: str) -> tuple[str, str]:
    """(base, quote) from a six-letter pair. The provider suffix (for example -op) is ignored."""
    letters = symbol[:6]
    if len(letters) != 6 or not letters.isalpha():
        raise ValueError(f"not a currency pair: {symbol!r}")
    return letters[:3].upper(), letters[3:].upper()


def exposure(candidate: Candidate) -> dict[str, int]:
    """Net exposure per currency: +1 long, -1 short."""
    base, quote = currencies(candidate.symbol)
    side = 1 if candidate.direction == "BUY" else -1
    return {base: side, quote: -side}


def rank_key(c: Candidate) -> tuple[int, int, int]:
    return (-c.agreeing_groups, c.opposing_groups, c.asset_id)


def select(candidates: list[Candidate], last_signal_second: Mapping[int, int],
           cooldown_seconds: int) -> list[Candidate]:
    """The candidates to act on, best first, after the cooldown and exposure guards."""
    if cooldown_seconds < 0:
        raise ValueError("cooldown_seconds must be >= 0")
    chosen: list[Candidate] = []
    held: dict[str, int] = {}  # currency -> the exposure side already taken
    for c in sorted(candidates, key=rank_key):
        last = last_signal_second.get(c.asset_id)
        if last is not None and c.signal_second - last < cooldown_seconds:
            continue
        ex = exposure(c)
        if any(held.get(cur) == side for cur, side in ex.items()):
            continue
        chosen.append(c)
        for cur, side in ex.items():
            held.setdefault(cur, side)
    return chosen
