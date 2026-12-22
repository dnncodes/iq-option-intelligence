"""Data contracts shared by the market data, strategy and signal layers.

These models are the single source of truth for shapes that cross module
boundaries. They are frozen and forbid unknown fields, so a producer cannot
silently add a field (for example a fabricated probability) that consumers
would then trust.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MarketCategory(StrEnum):
    SPOT = "SPOT"
    OTC = "OTC"
    UNVERIFIED = "UNVERIFIED"
    CLASSIFICATION_CONFLICT = "CLASSIFICATION_CONFLICT"


class Direction(StrEnum):
    """Strategy direction. UNAVAILABLE is distinct from NEUTRAL by design."""

    BUY = "BUY"
    SELL = "SELL"
    NEUTRAL = "NEUTRAL"
    UNAVAILABLE = "UNAVAILABLE"


class DataQuality(StrEnum):
    HEALTHY = "HEALTHY"
    DELAYED = "DELAYED"
    INCOMPLETE = "INCOMPLETE"
    STALE = "STALE"
    DISCONNECTED = "DISCONNECTED"
    INVALID = "INVALID"


class SignalState(StrEnum):
    STRONG_BUY = "STRONG BUY"
    BUY = "BUY"
    NEUTRAL = "NEUTRAL"
    SELL = "SELL"
    STRONG_SELL = "STRONG SELL"
    NO_TRADE = "NO TRADE"


Timeframe = Literal["M1", "M5", "M15", "M30", "H1", "H4", "D1"]
Expiration = Literal["1m", "2m", "3m", "5m", "10m", "15m"]
TIMEFRAME_SECONDS: dict[str, int] = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,  # the FIBO anchor (UTC day); the API still offers M1 to H1 only
}


class Instrument(_Contract):
    """A tradable instrument from the catalogue.

    Classification must carry provenance. Symbol suffixes and display names are
    never sufficient evidence, so a category is only SPOT or OTC when a provider
    supplied it with a source.
    """

    instrument_id: int = Field(ge=1)
    canonical_symbol: str = Field(min_length=1, max_length=32)
    display_name: str = Field(min_length=1, max_length=128)
    category: MarketCategory
    provider: str = Field(min_length=1, max_length=64)
    provider_identifier: str = Field(min_length=1, max_length=128)
    classification_source: str | None = Field(default=None, max_length=128)
    last_verified_at: datetime
    is_available: bool

    @model_validator(mode="after")
    def _classified_needs_provenance(self) -> Instrument:
        needs_source = self.category in (MarketCategory.SPOT, MarketCategory.OTC)
        if needs_source and not self.classification_source:
            raise ValueError("SPOT and OTC classifications require a classification_source")
        return self


class Candle(_Contract):
    """One OHLC candle. Volume is optional because not every feed supplies it."""

    instrument_id: int = Field(ge=1)
    timeframe: Timeframe
    open_time: datetime
    close_time: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float | None = Field(default=None, ge=0)
    is_complete: bool
    source: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def _ohlc_consistent(self) -> Candle:
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("OHLC invariant violated: low <= open/close <= high")
        if self.close_time <= self.open_time:
            raise ValueError("close_time must be after open_time")
        expected = timedelta(seconds=TIMEFRAME_SECONDS[self.timeframe])
        if self.close_time - self.open_time != expected:
            raise ValueError(f"candle span must equal the {self.timeframe} interval")
        return self


class StrategyResult(_Contract):
    """Standard output of one strategy evaluation.

    No probability field exists here on purpose. A strategy may not report a
    percentage unless it has been separately calibrated, and `strategy_score`
    is the uncalibrated internal score only.
    """

    strategy_id: Literal["strategy_1", "strategy_2", "strategy_3", "strategy_4",
                         "strategy_5", "strategy_6", "strategy_7"]
    strategy_name: str = Field(min_length=1, max_length=128)
    strategy_version: str = Field(min_length=1, max_length=32)
    instrument_id: int = Field(ge=1)
    market_category: MarketCategory
    timeframe: Timeframe
    candle_timestamp: datetime
    calculation_timestamp: datetime
    direction: Direction
    signal_state: Literal["ACTIVE", "INACTIVE", "REJECTED"]
    indicator_values: dict[str, float | None] = Field(default_factory=dict)
    confirmation_status: Literal["CONFIRMED", "NOT_CONFIRMED", "NOT_APPLICABLE"]
    rejection_reasons: tuple[str, ...] = ()
    validity: bool
    data_quality: DataQuality
    strategy_score: float | None = Field(default=None, ge=-1.0, le=1.0)

    @model_validator(mode="after")
    def _unavailable_is_not_valid(self) -> StrategyResult:
        if self.direction is Direction.UNAVAILABLE and self.validity:
            raise ValueError("an UNAVAILABLE strategy cannot be valid")
        if self.calculation_timestamp < self.candle_timestamp:
            raise ValueError("calculation_timestamp cannot precede candle_timestamp")
        return self
