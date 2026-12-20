from app.evaluation.selection import Admitted, Hit, SymbolData, combined_test, select


def test_family_is_admitted_only_above_the_half_lower_bound_with_enough_decided():
    stats = {
        "strong": (700, 1000),   # lower bound well above 0.5
        "weak": (510, 1000),     # lower bound below 0.5
        "thin": (80, 100),       # strong rate but under min_decided
    }
    admitted = select(stats)
    assert set(admitted) == {"strong"}
    assert admitted["strong"].weight > 0


def test_family_at_exactly_half_is_not_admitted():
    assert select({"flat": (500, 1000)}) == {}


def _data(hits, opens, closes, embargo):
    return SymbolData(1, opens, closes, cutoff=0, embargo_start=embargo, hits=hits)


def test_conflicting_families_on_one_candle_emit_no_signal():
    # Rising and falling prices so every decision on this candle has a label.
    t = 1_000_000
    opens = {t + 60 * k: 1.0 for k in range(10)}
    closes = {t + 60 * k: 1.0 + 0.01 * k for k in range(10)}
    hits = [Hit("a.x", t, "BUY"), Hit("b.y", t, "SELL")]
    admitted = {
        "a.x": Admitted("a.x", 700, 1000, 0.7, 0.67, 0.0, 0.0, 0.17),
        "b.y": Admitted("b.y", 700, 1000, 0.7, 0.67, 0.0, 0.0, 0.17),
    }
    summaries, emitted, conflicts = combined_test([_data(hits, opens, closes, 0)], admitted)
    assert emitted == 0
    assert conflicts == 1
    assert summaries[3].decided == 0


def test_agreeing_families_emit_one_combined_signal_and_label_it():
    t = 1_000_000
    opens = {t + 60 * k: 1.0 for k in range(10)}
    closes = {t + 60 * k: 1.0 + 0.01 * k for k in range(10)}
    hits = [Hit("a.x", t, "BUY")]
    admitted = {"a.x": Admitted("a.x", 700, 1000, 0.7, 0.67, 0.0, 0.0, 0.17)}
    summaries, emitted, conflicts = combined_test([_data(hits, opens, closes, 0)], admitted)
    assert emitted == 1
    assert conflicts == 0
    assert summaries[2].wins + summaries[2].losses + summaries[2].ties == 1


def test_holm_correction_removes_a_family_that_passes_only_uncorrected():
    # 14 families, each with p around 0.01 uncorrected: none survives Holm at 0.05 with m = 14.
    from app.evaluation.selection import select as sel

    stats = {f"f{i}": (5_400, 10_000) for i in range(14)}  # rate 0.54, p ~ 1e-9 each
    assert len(sel(stats)) == 14  # very strong, all survive
    borderline = {f"g{i}": (5_100, 10_000) for i in range(14)}  # rate 0.51, p ~ 0.02
    assert sel(borderline) == {}  # 0.02 > 0.05/14 for the first rank, so Holm rejects none


def test_family_with_rate_at_half_or_below_is_never_admitted():
    from app.evaluation.selection import select as sel

    assert sel({"low": (4_800, 10_000)}) == {}


def test_selection_covers_strategy_1_and_proposed_strategy_2_and_blocks_source_strategy_2():
    from app.evaluation.selection import BLOCKED_STRATEGIES, DEFAULT_STRATEGIES

    assert "strategy_1" in DEFAULT_STRATEGIES
    assert "strategy_2_proposed" in DEFAULT_STRATEGIES
    assert "strategy_2" not in DEFAULT_STRATEGIES
    assert "strategy_2" in BLOCKED_STRATEGIES


def test_proposed_reversal_families_are_selected_and_labelled_proposed():
    from app.evaluation.selection import is_proposed
    from app.strategies import strategy_5

    assert set(strategy_5.PROPOSED_FAMILIES) == {"td_reversal_sell", "td_reversal_buy"}
    assert set(strategy_5.PROPOSED_FAMILIES) <= set(strategy_5.FAMILIES)
    assert is_proposed("strategy_5.td_reversal_sell")
    assert is_proposed("strategy_2_proposed.macd_cross")
    assert not is_proposed("strategy_4.bear_down")


def test_proposed_strategy_2_evaluates_on_a_synthetic_run_without_error():
    from app.strategies import strategy_2_proposed as s2p
    from app.strategies.families import OHLC

    t0 = 1_700_000_000
    bars = []
    price = 100.0
    for k in range(400):
        o = price
        price = price + (0.3 if k % 7 < 4 else -0.2)
        bars.append(OHLC(open=o, high=max(o, price) + 0.1, low=min(o, price) - 0.1, close=price))
    times = [t0 + 60 * k for k in range(400)]
    out = s2p.evaluate(bars, times)
    assert set(out) == set(s2p.FAMILIES)
    for _family, hits in out.items():
        for index, direction in hits:
            assert 0 <= index < len(bars)
            assert direction.value in ("BUY", "SELL")


def test_shared_window_spans_all_symbols_not_each_symbol_alone():
    import sqlite3

    from app.evaluation.selection import shared_window

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE candles_history (instrument_id INT, size INT, from_ts INT)")
    conn.executemany(
        "INSERT INTO candles_history VALUES (?, 60, ?)",
        [(1, 1_000), (1, 5_000), (2, 3_000), (2, 9_000)],  # symbol 1 spans 1000-5000 only
    )
    assert shared_window(conn, [1]) == (1_000, 5_000)
    assert shared_window(conn, [1, 2]) == (1_000, 9_000)
    assert shared_window(conn, []) is None
