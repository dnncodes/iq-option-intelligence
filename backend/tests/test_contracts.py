from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.contracts.models import (
    Candle,
    DataQuality,
    Direction,
    Instrument,
    MarketCategory,
    StrategyResult,
)

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def _candle(**overrides):
    base = dict(
        instrument_id=1,
        timeframe="M1",
        open_time=T0,
        close_time=T0 + timedelta(minutes=1),
        open=1.10,
        high=1.12,
        low=1.09,
        close=1.11,
        volume=None,
        is_complete=True,
        source="test",
    )
    base.update(overrides)
    return base


def _instrument(**overrides):
    base = dict(
        instrument_id=1,
        canonical_symbol="EURUSD",
        display_name="EUR/USD",
        category=MarketCategory.SPOT,
        provider="test",
        provider_identifier="1",
        classification_source="provider-catalogue",
        last_verified_at=T0,
        is_available=True,
    )
    base.update(overrides)
    return base


def _strategy(**overrides):
    base = dict(
        strategy_id="strategy_1",
        strategy_name="Trend Momentum",
        strategy_version="1.0.0",
        instrument_id=1,
        market_category=MarketCategory.SPOT,
        timeframe="M1",
        candle_timestamp=T0,
        calculation_timestamp=T0 + timedelta(seconds=5),
        direction=Direction.BUY,
        signal_state="ACTIVE",
        confirmation_status="CONFIRMED",
        validity=True,
        data_quality=DataQuality.HEALTHY,
    )
    base.update(overrides)
    return base


def test_valid_candle_accepted():
    assert Candle(**_candle()).is_complete is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"high": 1.05},  # high below close
        {"low": 1.20},  # low above open
        {"close_time": T0},  # zero span
        {"close_time": T0 + timedelta(minutes=5)},  # span not equal to M1
    ],
)
def test_invalid_candle_rejected(overrides):
    with pytest.raises(ValidationError):
        Candle(**_candle(**overrides))


def test_spot_requires_classification_source():
    with pytest.raises(ValidationError):
        Instrument(**_instrument(classification_source=None))


def test_unverified_needs_no_source():
    inst = Instrument(**_instrument(category=MarketCategory.UNVERIFIED, classification_source=None))
    assert inst.category is MarketCategory.UNVERIFIED


def test_strategy_result_has_no_probability_field():
    with pytest.raises(ValidationError):
        StrategyResult(**_strategy(probability=0.87))


def test_unavailable_cannot_be_valid():
    with pytest.raises(ValidationError):
        StrategyResult(**_strategy(direction=Direction.UNAVAILABLE, validity=True))


def test_calculation_cannot_precede_candle():
    with pytest.raises(ValidationError):
        StrategyResult(**_strategy(calculation_timestamp=T0 - timedelta(seconds=1)))


def test_models_are_immutable():
    candle = Candle(**_candle())
    with pytest.raises(ValidationError):
        candle.close = 2.0  # type: ignore[misc]
