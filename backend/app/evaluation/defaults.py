"""Default quality inputs for evaluating every strategy, plus each strategy's source defaults.

Two kinds of value live here, and they are kept apart on purpose:

1. QUALITY defaults: how signals are labelled, scored and gated. They apply to all strategies
   equally. Every value is a short-expiry setting (2, 3 or 5 minutes) or a statistical gate.
   None of them is a trading rule and none is a claimed accuracy.
2. SOURCE defaults: the numeric inputs each supplied script declares in its own `input()` calls,
   copied exactly. They are not tuned here. Where a source declares no numeric default, the entry
   is absent rather than invented.

Values that depend on facts not yet verified are None: the broker payout ratio (breakeven cannot
be computed without it) and the expiry rule (candle-aligned or elapsed time).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType

from app.evaluation.stats import Z_95

MINUTE_SECONDS = 60


@dataclass(frozen=True)
class QualityDefaults:
    # Expiries tested for every strategy, in seconds: 2, 3 and 5 minutes.
    expiries_seconds: tuple[int, ...] = (2 * MINUTE_SECONDS, 3 * MINUTE_SECONDS, 5 * MINUTE_SECONDS)
    # The single expiry the parameter search and the headline comparison use.
    score_expiry_seconds: int = 3 * MINUTE_SECONDS
    # A rate is reported only with at least this many decided trades.
    min_decided: int = 200
    # Two-sided confidence for the Wilson interval (z value, 95%).
    confidence_z: float = Z_95
    # Share of the history used for training; the rest is held out for testing.
    train_fraction: float = 0.5
    # Seconds of embargo after the training cutoff, so no test trade is open across the split.
    embargo_seconds: int = 5 * MINUTE_SECONDS + MINUTE_SECONDS  # longest expiry plus one candle
    # Required contiguity: a signal needs an unbroken run of closed candles. Gaps are never filled.
    require_contiguous_candles: bool = True
    # Broker payout ratio. Not verified (docs/provider-verification.md): breakeven is None.
    payout_ratio: float | None = None


QUALITY = QualityDefaults()


@dataclass(frozen=True)
class SourceDefaults:
    """Numeric inputs declared by one supplied script, with the source file they come from."""

    source_file: str
    inputs: MappingProxyType = field(default_factory=lambda: MappingProxyType({}))


def _src(file: str, **values: int | str) -> SourceDefaults:
    return SourceDefaults(file, MappingProxyType(dict(values)))


# Every value is copied from the source named in `source_file`. Average and price selections are
# 1-based indices into lists that were not supplied, so they are recorded as indices only.
SOURCE_DEFAULTS: MappingProxyType[str, SourceDefaults] = MappingProxyType({
    "strategy_1": _src(
        "strategy_1_everton_script.txt",
        fast_period=1, slow_period=34, signal_period=5,
    ),
    "strategy_2": _src(
        "strategy_2_assaltando_a_iq1.txt",
        fast_period=2, slow_period=8, signal_period=6, trend_period=200,
        fast_average_index=2, slow_average_index=2, trend_average_index=2,
        signal_average_index=2, filter_timeframe="5m", check_timeframe="1m",
    ),
    "strategy_3": _src(
        "strategy_3_king.txt",
        sma_period=21, ema_period=5,
    ),
    "strategy_4": _src(
        "strategy_4_setup_circulo_pro.txt",
        channel_period=10, micro_ema_period=10, macro_ema_period=100,
        fast_ema_period=3, slow_ema_period=13,
    ),
    "strategy_5": _src(
        "strategy_5_trader_price_2024.txt",
        count_lookback=4, setup_count=9,
    ),
    "strategy_6": _src("strategy_6_iqsignal.txt"),  # colours only; no numeric inputs
    "strategy_7": _src(
        "strategy_7_double_engulfing.txt",
        fast_period=12, slow_period=26, trend_period=100,
        fast_average_index=2, slow_average_index=2, trend_average_index=2,
        filter_timeframe="5m", check_timeframe="1m",
    ),
})
