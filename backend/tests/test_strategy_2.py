"""Strategy 2 families against hand-checked fixtures, one condition at a time.

Each fixture is written so that the condition under test holds and the bars around it are flat,
so that only the intended family fires. Averages are supplied directly, since the source does not
say which averages to use (see docs/strategies/strategy_2.md).
"""

from app.contracts.models import Direction
from app.strategies.strategy_2 import MIN_BARS, Bar, Indicators, family_directions

FLAT = Bar(1.0, 1.0)


def none_series(n: int) -> list[None]:
    return [None] * n


def indicators(n: int, **series: list) -> Indicators:
    base = {"fast": none_series(n), "slow": none_series(n), "trend": none_series(n),
            "macd": none_series(n), "signal": none_series(n)}
    base.update(series)
    return Indicators(**base)


def only(result: dict[str, Direction], family: str) -> Direction:
    """The direction of `family`; every other family must be NEUTRAL."""
    others = {k: v for k, v in result.items() if k != family}
    assert all(v is Direction.NEUTRAL for v in others.values()), others
    return result[family]


def test_engulfing_buy_fires_only_with_the_ma_order():
    bars = [FLAT, FLAT, Bar(1.2, 1.0), Bar(0.98, 1.25)]  # bearish then bullish engulfing
    ind = indicators(4, fast=[None, None, None, 1.1], slow=[None, None, None, 1.0],
                     trend=[None, None, None, 0.9])
    assert only(family_directions(bars, ind, []), "engulfing") is Direction.BUY


def test_engulfing_sell_is_the_mirror_image():
    bars = [FLAT, FLAT, Bar(1.0, 1.2), Bar(1.25, 0.98)]  # bullish then bearish engulfing
    ind = indicators(4, fast=[None, None, None, 1.2], slow=[None, None, None, 1.3],
                     trend=[None, None, None, 1.4])
    assert only(family_directions(bars, ind, []), "engulfing") is Direction.SELL


def test_engulfing_needs_the_ma_order_it_is_neutral_without_averages():
    bars = [FLAT, FLAT, Bar(1.2, 1.0), Bar(0.98, 1.25)]
    assert family_directions(bars, indicators(4), [])["engulfing"] is Direction.NEUTRAL


def test_double_engulfing_buy_needs_the_filter_timeframe_too():
    bars = [FLAT, FLAT, Bar(1.2, 1.0), Bar(0.98, 1.25)]
    filter_bars = [Bar(1.2, 1.0), Bar(0.98, 1.25)]  # offset 2 then offset 1 (the latest)
    result = family_directions(bars, indicators(4), filter_bars)
    assert only(result, "double_engulfing") is Direction.BUY


def test_double_engulfing_without_filter_bars_is_neutral():
    bars = [FLAT, FLAT, Bar(1.2, 1.0), Bar(0.98, 1.25)]
    assert family_directions(bars, indicators(4), [])["double_engulfing"] is Direction.NEUTRAL


def test_outside_bar_buy_on_the_three_bar_pattern():
    bars = [Bar(1.0, 1.1), Bar(1.0, 1.2), Bar(1.3, 1.1), Bar(1.0, 1.2)]
    result = family_directions(bars, indicators(4), [])
    assert only(result, "outside_bar") is Direction.BUY


def test_macd_crosses_fire_together_on_a_single_upward_cross():
    # MACD crosses its signal upward, crosses zero upward, and the histogram crosses zero upward.
    bars = [FLAT, FLAT, FLAT, Bar(1.0, 1.2)]
    ind = indicators(
        4,
        macd=[None, None, -0.1, 0.1],
        signal=[None, None, 0.0, 0.05],
        fast=[None, None, None, 1.1],
        trend=[None, None, None, 1.0],
    )
    result = family_directions(bars, ind, [])
    assert result["macd_cross"] is Direction.BUY
    assert result["macd_zero_cross"] is Direction.BUY
    assert result["histogram_cross"] is Direction.BUY


def test_macd_crosses_sell_on_the_mirror_cross():
    bars = [FLAT, FLAT, FLAT, Bar(1.2, 1.0)]
    ind = indicators(
        4,
        macd=[None, None, 0.1, -0.1],
        signal=[None, None, 0.0, -0.05],
        fast=[None, None, None, 1.1],
        trend=[None, None, None, 1.2],
    )
    result = family_directions(bars, ind, [])
    assert result["macd_cross"] is Direction.SELL
    assert result["macd_zero_cross"] is Direction.SELL
    assert result["histogram_cross"] is Direction.SELL


def test_undefined_average_makes_the_family_neutral_not_a_signal():
    bars = [FLAT, FLAT, FLAT, Bar(1.0, 1.2)]
    ind = indicators(4, macd=[None, None, -0.1, 0.1], signal=[None, None, 0.0, 0.05])
    result = family_directions(bars, ind, [])
    assert result["macd_cross"] is Direction.NEUTRAL  # fast and trend are undefined
    assert result["macd_zero_cross"] is Direction.BUY  # needs only MACD


def test_too_few_bars_gives_neutral_for_every_family():
    bars = [FLAT] * (MIN_BARS - 1)
    result = family_directions(bars, indicators(MIN_BARS - 1), [])
    assert set(result.values()) == {Direction.NEUTRAL}


def test_source_defaults_match_the_input_calls_in_the_source_file():
    """Drift guard: the defaults must equal the values in the source's input() calls."""
    from pathlib import Path

    from app.strategies.strategy_2 import SOURCE_DEFAULTS

    src = (Path(__file__).resolve().parents[2] / "docs/strategies/source/"
           "strategy_2_assaltando_a_iq1.txt").read_text(encoding="utf-8")
    d = SOURCE_DEFAULTS
    assert f'MaFast_period = input({d.fast_period},"Ma Fast period"' in src
    assert f'MaSlow_period = input({d.slow_period},"Ma Slow period"' in src
    assert f'Signal_period = input({d.signal_period},"Signal period"' in src
    assert f'MaTrend_period = input({d.trend_period},"Ma Trend period"' in src
    assert f'MaFast_average = input({d.fast_average_index},"Ma Fast average"' in src
    assert f'MaSlow_average = input({d.slow_average_index},"Ma Slow average"' in src
    assert f'MaTrend_average = input({d.trend_average_index},"Ma Trend average"' in src
    assert "filter_pa_index = input(8," in src  # filter_source[8] == "5m"
    assert d.filter_timeframe == "5m"
    assert "candle_time_res = input(6," in src  # candle_time[6] == "1m"
    assert d.check_timeframe == "1m"


def test_outside_bar_sell_on_the_mirror_pattern():
    bars = [Bar(1.2, 1.0), Bar(1.3, 1.1), Bar(1.0, 1.2), Bar(1.2, 1.0)]
    result = family_directions(bars, indicators(4), [])
    assert only(result, "outside_bar") is Direction.SELL


def test_double_engulfing_sell_needs_the_bearish_filter_engulfing():
    bars = [FLAT, FLAT, Bar(1.0, 1.2), Bar(1.25, 0.98)]
    filter_bars = [Bar(1.0, 1.2), Bar(1.25, 0.98)]
    result = family_directions(bars, indicators(4), filter_bars)
    assert only(result, "double_engulfing") is Direction.SELL


def test_double_engulfing_sell_is_neutral_when_filter_is_not_bearish():
    bars = [FLAT, FLAT, Bar(1.0, 1.2), Bar(1.25, 0.98)]
    filter_bars = [Bar(1.0, 1.2), Bar(0.98, 1.25)]  # latest filter bar is bullish
    result = family_directions(bars, indicators(4), filter_bars)
    assert result["double_engulfing"] is Direction.NEUTRAL


def test_mismatched_indicator_lengths_raise_instead_of_reading_the_wrong_bar():
    import pytest

    bars = [FLAT] * 4
    for name in ("fast", "slow", "trend", "macd", "signal"):
        too_short = indicators(3)
        too_long = indicators(5)
        for ind in (too_short, too_long):
            with pytest.raises(ValueError, match=name):
                # Only the one field under test is misaligned; the others match the bars.
                bad = Indicators(
                    fast=ind.fast if name == "fast" else [None] * 4,
                    slow=ind.slow if name == "slow" else [None] * 4,
                    trend=ind.trend if name == "trend" else [None] * 4,
                    macd=ind.macd if name == "macd" else [None] * 4,
                    signal=ind.signal if name == "signal" else [None] * 4,
                )
                family_directions(bars, bad, [])
