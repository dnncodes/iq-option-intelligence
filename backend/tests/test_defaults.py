"""Quality defaults and source defaults. Drift guards check each value against its source file."""

from pathlib import Path

from app.evaluation import defaults as d
from app.evaluation import minute_replay, optimise, replay

SOURCES = Path(__file__).resolve().parents[2] / "docs/strategies/source"


def test_quality_defaults_match_the_values_the_code_already_used():
    q = d.QUALITY
    assert q.expiries_seconds == (120, 180, 300)
    assert q.score_expiry_seconds == 180
    assert q.min_decided == 200
    assert q.train_fraction == 0.5
    assert q.embargo_seconds == 360


def test_every_consumer_reads_the_single_source_of_truth():
    q = d.QUALITY
    assert replay.EXPIRIES == q.expiries_seconds
    assert optimise.SCORE_EXPIRY == q.score_expiry_seconds
    assert optimise.MIN_DECIDED == q.min_decided
    assert minute_replay.SCORE_MINUTES == q.score_expiry_seconds // 60
    assert replay.run_prepared.__defaults__[0] == q.train_fraction
    assert minute_replay.split_summaries.__defaults__[-1] == q.train_fraction


def test_score_expiry_is_one_of_the_tested_expiries():
    assert d.QUALITY.score_expiry_seconds in d.QUALITY.expiries_seconds


def test_payout_is_unset_so_breakeven_cannot_be_quoted():
    assert d.QUALITY.payout_ratio is None


def test_all_seven_strategies_have_a_source_entry():
    assert set(d.SOURCE_DEFAULTS) == {f"strategy_{i}" for i in range(1, 8)}


def test_source_files_exist():
    for entry in d.SOURCE_DEFAULTS.values():
        assert (SOURCES / entry.source_file).is_file(), entry.source_file


def test_strategy_1_defaults_match_source():
    text = (SOURCES / "strategy_1_everton_script.txt").read_text(encoding="utf-8")
    inputs = d.SOURCE_DEFAULTS["strategy_1"].inputs
    assert f"MaFast_period = input({inputs['fast_period']}," in text
    assert f"MaSlow_period = input({inputs['slow_period']}," in text
    assert f"Signal_period = input({inputs['signal_period']}," in text


def test_strategy_2_defaults_match_source():
    text = (SOURCES / "strategy_2_assaltando_a_iq1.txt").read_text(encoding="utf-8")
    inputs = d.SOURCE_DEFAULTS["strategy_2"].inputs
    assert f"MaTrend_period = input({inputs['trend_period']}," in text
    assert "filter_pa_index = input(8," in text and inputs["filter_timeframe"] == "5m"


def test_strategy_3_defaults_match_source():
    text = (SOURCES / "strategy_3_king.txt").read_text(encoding="utf-8")
    inputs = d.SOURCE_DEFAULTS["strategy_3"].inputs
    assert f"SMA_period = input({inputs['sma_period']}," in text
    assert f"EMA_period = input({inputs['ema_period']}," in text


def test_strategy_4_defaults_match_source():
    text = (SOURCES / "strategy_4_setup_circulo_pro.txt").read_text(encoding="utf-8")
    inputs = d.SOURCE_DEFAULTS["strategy_4"].inputs
    assert f'emab_per = input {{default = "{inputs["macro_ema_period"]}"' in text
    assert f'emac_per = input {{default = "{inputs["fast_ema_period"]}"' in text
    assert f'doch_time = input {{default = "{inputs["channel_period"]}"' in text


def test_strategy_5_defaults_match_source():
    text = (SOURCES / "strategy_5_trader_price_2024.txt").read_text(encoding="utf-8")
    inputs = d.SOURCE_DEFAULTS["strategy_5"].inputs
    assert f"close[{inputs['count_lookback']}]" in text
    assert f"== {inputs['setup_count']}" in text


def test_strategy_7_defaults_match_source():
    text = (SOURCES / "strategy_7_double_engulfing.txt").read_text(encoding="utf-8")
    inputs = d.SOURCE_DEFAULTS["strategy_7"].inputs
    assert f"MaFast_period = input({inputs['fast_period']}," in text
    assert f"MaSlow_period = input({inputs['slow_period']}," in text
    assert f"MaTrend_period = input({inputs['trend_period']}," in text
