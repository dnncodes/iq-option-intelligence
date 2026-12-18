"""Strategy registry: seven independent slots, no strategy logic.

Each slot is strategy_1 .. strategy_7. A slot holds a template only when one
has been supplied and validated. An empty slot reports UNAVAILABLE, never
NEUTRAL: an unavailable strategy must not count as a neutral vote.

No trading logic lives in this module. Templates are added later from the
user's supplied source code.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app.contracts.models import DataQuality, Direction, MarketCategory, StrategyResult, Timeframe

STRATEGY_IDS = tuple(f"strategy_{i}" for i in range(1, 8))


class StrategyTemplate(Protocol):
    """Interface a supplied template must implement."""

    name: str
    version: str

    def evaluate(
        self, instrument_id: int, timeframe: Timeframe, now: datetime
    ) -> StrategyResult: ...


@dataclass
class Slot:
    strategy_id: str
    template: StrategyTemplate | None = None
    enabled: bool = True
    notes: list[str] = field(default_factory=list)

    @property
    def loaded(self) -> bool:
        return self.template is not None


class StrategyRegistry:
    def __init__(self) -> None:
        self._slots: dict[str, Slot] = {sid: Slot(sid) for sid in STRATEGY_IDS}

    def slot(self, strategy_id: str) -> Slot:
        if strategy_id not in self._slots:
            raise KeyError(f"unknown strategy id: {strategy_id}")
        return self._slots[strategy_id]

    def load(self, strategy_id: str, template: StrategyTemplate) -> None:
        """Install a template into a slot. Replaces any previous template."""
        slot = self.slot(strategy_id)
        if not getattr(template, "name", None) or not getattr(template, "version", None):
            raise ValueError("a template must declare name and version")
        slot.template = template

    def unload(self, strategy_id: str) -> None:
        self.slot(strategy_id).template = None

    def set_enabled(self, strategy_id: str, enabled: bool) -> None:
        self.slot(strategy_id).enabled = enabled

    def status(self) -> list[dict[str, object]]:
        return [
            {
                "strategy_id": sid,
                "loaded": slot.loaded,
                "enabled": slot.enabled,
                "name": slot.template.name if slot.template else None,
                "version": slot.template.version if slot.template else None,
            }
            for sid, slot in self._slots.items()
        ]

    def evaluate_all(
        self,
        instrument_id: int,
        category: MarketCategory,
        timeframe: Timeframe,
        now: datetime,
        on_error: Callable[[str, Exception], None] | None = None,
    ) -> list[StrategyResult]:
        """Run every slot. Empty, disabled or failing slots yield UNAVAILABLE."""
        results: list[StrategyResult] = []
        for sid, slot in self._slots.items():
            if not slot.enabled or slot.template is None:
                reason = "not loaded or disabled"
                results.append(_unavailable(sid, instrument_id, category, timeframe, now, reason))
                continue
            try:
                result = slot.template.evaluate(instrument_id, timeframe, now)
            except Exception as exc:  # a failing template must not stop the others
                if on_error:
                    on_error(sid, exc)
                reason = "template raised an error"
                results.append(_unavailable(sid, instrument_id, category, timeframe, now, reason))
                continue
            if result.strategy_id != sid:
                reason = "strategy id mismatch"
                results.append(_unavailable(sid, instrument_id, category, timeframe, now, reason))
            else:
                results.append(result)
        return results


def _unavailable(
    strategy_id: str,
    instrument_id: int,
    category: MarketCategory,
    timeframe: Timeframe,
    now: datetime,
    reason: str,
) -> StrategyResult:
    return StrategyResult(
        strategy_id=strategy_id,  # type: ignore[arg-type]
        strategy_name="(not loaded)",
        strategy_version="0",
        instrument_id=instrument_id,
        market_category=category,
        timeframe=timeframe,
        candle_timestamp=now,
        calculation_timestamp=now,
        direction=Direction.UNAVAILABLE,
        signal_state="INACTIVE",
        confirmation_status="NOT_APPLICABLE",
        rejection_reasons=(reason,),
        validity=False,
        data_quality=DataQuality.INVALID,
        strategy_score=None,
    )
