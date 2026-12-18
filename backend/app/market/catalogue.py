"""Verified instrument mapping for the live stream.

Active IDs come from the `initialization-data` catalogue (see
docs/provider-verification.md). Each entry records the evidence used.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ActiveInstrument:
    active_id: int
    canonical_symbol: str
    catalogue_name: str
    evidence: str


# EUR/USD. The catalogue name is `front.EURUSD-op`. The instrument type is
# inferred from the name and the price match, so confirm before relying on it.
EUR_USD = ActiveInstrument(
    active_id=1861,
    canonical_symbol="EURUSD",
    catalogue_name="front.EURUSD-op",
    evidence="catalogue name + candle prices match the EUR/USD chart",
)

KNOWN = {EUR_USD.active_id: EUR_USD}
