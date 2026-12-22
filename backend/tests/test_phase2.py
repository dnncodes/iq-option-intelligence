"""Phase 2: gap-tolerant minutes, per-asset isolation, walk-forward calibration, shadow trades,
ranking and the asset list. Each test isolates one rule so a failure names the rule that broke."""

from __future__ import annotations

import sqlite3

import pytest

from app import shadow, shadow_store
from app.config import parse_asset_ids
from app.evaluation import calibrate
from app.evaluation.outcomes import Labelled, Outcome, Signal
from app.evaluation.stats import Summary
from app.market.candles import SecondBar, SecondBarStore, aggregate
from app.ranking import Candidate, currencies, select
from app.storage.bars import SecondBarRepository

ASSET = 1861
MIN_START = 1_800_000_000 - (1_800_000_000 % 60)  # aligned to a UTC minute


def bar(second: int, price: float = 1.1, asset: int = ASSET) -> SecondBar:
    return SecondBar(active_id=asset, second=second, open=price, high=price + 0.0001,
                     low=price - 0.0001, close=price, volume=None, phase=None)


def store_with(bars: list[SecondBar]) -> SecondBarStore:
    s = SecondBarStore(max_seconds=10_000)
    for b in bars:
        s.add(b)
    return s


def minutes_with_gap(total_minutes: int, gap_minute: int, gap_seconds: int,
                     gap_start_offset: int = 20) -> list[SecondBar]:
    """Seconds for `total_minutes`, with `gap_seconds` missing inside one minute."""
    bars = []
    for m in range(total_minutes):
        for s in range(60):
            if m == gap_minute and gap_start_offset <= s < gap_start_offset + gap_seconds:
                continue
            bars.append(bar(MIN_START + m * 60 + s))
    return bars


# --- Workstream 1: a short socket gap must not reset warm-up ------------------------------

def test_strict_minute_is_reset_by_a_six_second_gap():
    bars = minutes_with_gap(total_minutes=60, gap_minute=30, gap_seconds=6)
    now = MIN_START + 60 * 60
    candles = aggregate(store_with(bars), ASSET, "M1", now)  # strict: every second required
    incomplete = [c for c in candles if not c.is_complete]
    assert len(incomplete) == 1, "the gapped minute must be incomplete under strict mode"


def test_coverage_policy_keeps_a_six_second_gap_inside_warm_up():
    bars = minutes_with_gap(total_minutes=60, gap_minute=30, gap_seconds=6)
    now = MIN_START + 60 * 60
    candles = aggregate(store_with(bars), ASSET, "M1", now, min_coverage=50)
    assert all(c.is_complete for c in candles), "54 of 60 seconds must satisfy a 50-second floor"
    assert len(candles) == 60


def test_coverage_policy_still_rejects_a_thin_minute():
    bars = minutes_with_gap(total_minutes=60, gap_minute=30, gap_seconds=20)  # 40 of 60 kept
    now = MIN_START + 60 * 60
    candles = aggregate(store_with(bars), ASSET, "M1", now, min_coverage=50)
    assert [c.is_complete for c in candles].count(False) == 1


def test_gap_telemetry_counts_missing_seconds(tmp_path):
    from app.dashboard import _gap_telemetry

    conn = sqlite3.connect(str(tmp_path / "gaps.db"), isolation_level=None)
    SecondBarRepository(conn)
    rows = [(ASSET, b.second, b.open, b.high, b.low, b.close, None, None)
            for b in minutes_with_gap(total_minutes=60, gap_minute=30, gap_seconds=6)]
    conn.execute("BEGIN")
    conn.executemany("INSERT INTO second_bars (instrument_id, second, open, high, low, close, "
                     "volume, phase) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.execute("COMMIT")
    t = _gap_telemetry(conn, ASSET)
    assert t["gap_count"] == 1
    assert t["max_gap_seconds"] == 6
    assert t["missing_seconds"] == 6
    conn.close()


def test_default_policy_is_coverage_not_strict():
    from app.config import Settings

    assert Settings().minute_min_coverage_seconds == 50  # the policy default, not strict mode


# --- Workstream 2: one asset's gap never degrades another -----------------------------------

def test_gap_in_one_asset_does_not_change_another_assets_candles(tmp_path):
    from app.dashboard import _minute_candles

    conn = sqlite3.connect(str(tmp_path / "iso.db"), isolation_level=None)
    SecondBarRepository(conn)

    def insert(asset: int, seconds: list[int]) -> None:
        # One transaction for the whole batch: autocommit would fsync once per row.
        conn.execute("BEGIN")
        conn.executemany(
            "INSERT INTO second_bars (instrument_id, second, open, high, low, close) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(asset, s, 1.1, 1.1001, 1.0999, 1.1) for s in seconds])
        conn.execute("COMMIT")

    healthy = list(range(MIN_START, MIN_START + 60 * 60))
    insert(1861, healthy)
    insert(1862, list(range(MIN_START, MIN_START + 60 * 60, 7)))  # sparse, heavily gapped
    before = [(c.open_time, c.is_complete) for c in _minute_candles(conn, 1861)]
    # Replace asset 1862 with a fully gapped stream: asset 1861 must still be unchanged.
    conn.execute("DELETE FROM second_bars WHERE instrument_id = 1862")
    insert(1862, [s for s in range(MIN_START, MIN_START + 120)])
    after = [(c.open_time, c.is_complete) for c in _minute_candles(conn, 1861)]
    assert before == after
    assert before and all(done for _, done in before)
    conn.close()


def test_asset_list_rejects_bad_input():
    assert parse_asset_ids("1861, 1862,1861") == [1861, 1862]
    with pytest.raises(ValueError):
        parse_asset_ids("EURUSD")
    with pytest.raises(ValueError):
        parse_asset_ids(" , ")


# --- Workstream 2: ranking and currency exposure -------------------------------------------

def test_currency_exposure_blocks_same_side_duplicates():
    eur_buy = Candidate(1861, "EURUSD", "BUY", 5, 0, 1000)
    gbp_buy = Candidate(1862, "GBPUSD", "BUY", 4, 0, 1000)  # long USD short GBP: shares short USD
    chosen = select([eur_buy, gbp_buy], {}, cooldown_seconds=0)
    assert [c.asset_id for c in chosen] == [1861], "EURUSD BUY and GBPUSD BUY both short USD"


def test_opposite_exposure_is_allowed():
    eur_buy = Candidate(1861, "EURUSD", "BUY", 5, 0, 1000)
    usd_buy = Candidate(1863, "USDJPY", "BUY", 4, 0, 1000)  # long USD, so EUR side is not shared
    chosen = select([eur_buy, usd_buy], {}, cooldown_seconds=0)
    assert len(chosen) == 2


def test_cooldown_skips_a_recently_signalled_asset():
    c = Candidate(1861, "EURUSD", "BUY", 5, 0, 1000)
    assert select([c], {1861: 950}, cooldown_seconds=120) == []
    assert select([c], {1861: 800}, cooldown_seconds=120) == [c]


def test_ranking_prefers_more_agreement_then_fewer_opposing():
    weak = Candidate(1861, "EURUSD", "BUY", 4, 0, 1000)
    strong = Candidate(1863, "USDJPY", "SELL", 5, 1, 1000)
    best = Candidate(1864, "AUDUSD", "SELL", 5, 0, 1000)
    # 5 agreeing with 0 opposing ranks first; then 5 with 1 opposing; then 4 agreeing.
    # Exposure does not block any of them: no two share a currency side.
    chosen = select([weak, strong, best], {}, 0)
    assert [c.asset_id for c in chosen] == [1864, 1863, 1861]


def test_currency_parse_rejects_non_pairs():
    assert currencies("EURUSD-op") == ("EUR", "USD")
    with pytest.raises(ValueError):
        currencies("BTC")


# --- Workstream 4: shadow settlement feeds combined_sample ----------------------------------

@pytest.fixture()
def shadow_db(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "shadow.db"), isolation_level=None)
    SecondBarRepository(conn)  # applies every migration, including shadow_trades
    yield conn
    conn.close()


def put(conn, second: int, price: float) -> None:
    conn.execute("INSERT INTO second_bars (instrument_id, second, open, high, low, close) "
                 "VALUES (?, ?, ?, ?, ?, ?)",
                 (ASSET, second, price, price + 1e-5, price - 1e-5, price))


def test_win_loss_tie_are_settled_from_the_same_rule(shadow_db):
    base = 1_800_000_000
    shadow_store.record(shadow_db, ASSET, "BUY", base, "{}")       # three expiries each
    entry = base + 1
    put(shadow_db, entry, 1.1000)
    put(shadow_db, entry + 180, 1.1005)  # BUY rose at 3m -> WIN
    put(shadow_db, entry + 240, 1.0995)  # BUY fell at 4m -> LOSS
    put(shadow_db, entry + 300, 1.1000)  # equal at 5m -> TIE
    settled = shadow_store.settle_due(shadow_db, now=base + 1000)
    assert settled == 3
    got = dict(shadow_db.execute("SELECT expiry_s, outcome FROM shadow_trades").fetchall())
    assert got == {180: "WIN", 240: "LOSS", 300: "TIE"}


def test_tie_is_not_counted_as_decided(shadow_db):
    base = 1_800_000_000
    shadow_store.record(shadow_db, ASSET, "SELL", base, "{}")
    put(shadow_db, base + 1, 1.1)
    put(shadow_db, base + 1 + 300, 1.1)
    shadow_store.settle_due(shadow_db, now=base + 2000)
    decided, wins = shadow_store.decided_counts(shadow_db, ASSET, 300)
    assert (decided, wins) == (0, 0)


def test_missing_exit_waits_for_grace_then_is_unresolved(shadow_db):
    base = 1_800_000_000
    shadow_store.record(shadow_db, ASSET, "BUY", base, "{}")
    put(shadow_db, base + 1, 1.1)  # the exit bar never arrives
    # Shortly after the 3m expiry the exit is still within grace, so nothing settles yet.
    assert shadow_store.settle_due(shadow_db, now=base + 281) == 0
    # Well after every expiry and its grace, all three rows close as UNRESOLVED.
    assert shadow_store.settle_due(shadow_db, now=base + 1200) == 3
    outcomes = {r[0] for r in shadow_db.execute("SELECT outcome FROM shadow_trades")}
    assert outcomes == {"UNRESOLVED"}
    assert shadow_store.decided_counts(shadow_db, ASSET, 180) == (0, 0)


def test_record_is_idempotent(shadow_db):
    assert shadow_store.record(shadow_db, ASSET, "BUY", 1_800_000_000, "{}") == 3
    assert shadow_store.record(shadow_db, ASSET, "BUY", 1_800_000_000, "{}") == 0


def test_breakeven_matches_the_formula():
    assert shadow_store.breakeven(0.80) == pytest.approx(1 / 1.8)
    with pytest.raises(ValueError):
        shadow_store.breakeven(0)


def payload(gates_failing: set[str], direction="BUY", state="LIVE") -> dict:
    names = ["feed_live", "coverage", "consensus", "no_strong_veto", "combined_sample"]
    return {
        "asset": {"active_id": ASSET},
        "feed": {"state": state},
        "consensus": {"direction": direction, "buy": 5, "sell": 0, "neutral": 0,
                      "total_groups": 5, "threshold": 4, "groups": {}},
        "final_signal": {
            "minute_end": MIN_START + 600,
            "gates": [{"name": n, "passed": n not in gates_failing} for n in names],
        },
    }


def test_observe_records_when_only_combined_sample_fails(shadow_db):
    assert shadow.observe(shadow_db, payload({"combined_sample"})) == 3


def test_observe_refuses_when_a_real_gate_fails(shadow_db):
    assert shadow.observe(shadow_db, payload({"no_strong_veto"})) == 0
    assert shadow.observe(shadow_db, payload({"feed_live"})) == 0


def test_observe_refuses_without_a_live_feed_or_direction(shadow_db):
    assert shadow.observe(shadow_db, payload(set(), state="STALE")) == 0
    assert shadow.observe(shadow_db, payload(set(), direction=None)) == 0


# --- Workstream 3: calibration is walk-forward and deterministic ----------------------------

def lab(second: int, expiry: int, won: bool) -> Labelled:
    return Labelled(Signal(second, "BUY"), expiry,
                    Outcome.WIN if won else Outcome.LOSS)


def test_expiry_choice_ignores_the_test_half_when_selecting():
    train = {e: Summary(e, wins=60, losses=40) for e in calibrate.EXPIRIES_S}
    test_a = {e: Summary(e, wins=60, losses=40) for e in calibrate.EXPIRIES_S}
    test_b = {e: Summary(e, wins=0, losses=100) for e in calibrate.EXPIRIES_S}
    a = calibrate.choose_expiry(train, test_a, payout=0.8)
    b = calibrate.choose_expiry(train, test_b, payout=0.8)
    assert a["expiry_s"] == b["expiry_s"], "the test half must not change the choice"


def test_expiry_choice_is_insufficient_below_the_floor():
    thin = {e: Summary(e, wins=10, losses=5) for e in calibrate.EXPIRIES_S}
    result = calibrate.choose_expiry(thin, thin, payout=0.8)
    assert result["status"] == "insufficient_data"
    assert result["expiry_s"] is None


def test_expiry_requires_test_lower_bound_above_breakeven():
    train = {e: Summary(e, wins=120, losses=80) for e in calibrate.EXPIRIES_S}
    test_weak = {e: Summary(e, wins=55, losses=45) for e in calibrate.EXPIRIES_S}
    result = calibrate.choose_expiry(train, test_weak, payout=0.8)
    assert result["status"] in ("no_edge", "insufficient_data")


def test_filter_cutoff_is_chosen_on_train_only():
    # Train: low values win, high values lose. Test is the reverse, so a cutoff learned on
    # train must fail on test, and the filter must not be enabled.
    train = [(float(v), lab(v, 240, won=v < 50)) for v in range(100)]
    test = [(float(v), lab(v + 1000, 240, won=v >= 50)) for v in range(100)]
    result = calibrate.calibrate_filter("range_over_atr", train, test, 240)
    assert result.cutoff is not None and result.cutoff < 60
    assert result.enabled is False


def test_filter_is_enabled_only_when_out_of_sample_improves():
    train = [(float(v), lab(v, 240, won=v < 50)) for v in range(200)]
    test = [(float(v), lab(v + 1000, 240, won=v < 50)) for v in range(200)]
    result = calibrate.calibrate_filter("wick_over_body", train, test, 240)
    assert result.enabled is True
    assert result.test_n_kept >= calibrate.MIN_SAMPLE


def test_calibration_is_deterministic():
    samples = [(float(v), lab(v, 240, won=v % 3 == 0)) for v in range(150)]
    first = calibrate.calibrate_filter("range_over_atr", samples[:100], samples[100:], 240)
    second = calibrate.calibrate_filter("range_over_atr", samples[:100], samples[100:], 240)
    assert first == second


def test_features_are_measured_from_candles():
    from datetime import UTC, datetime, timedelta

    from app.contracts.models import Candle

    start = datetime(2026, 12, 22, tzinfo=UTC)
    candles = []
    for i in range(20):
        o = 1.10
        candles.append(Candle(
            instrument_id=ASSET, timeframe="M1",
            open_time=start + timedelta(minutes=i),
            close_time=start + timedelta(minutes=i + 1),
            open=o, high=o + 0.0010, low=o - 0.0010, close=o + 0.0002,
            volume=None, is_complete=True, source="test"))
    feats = calibrate.features_for(candles)
    last = feats[int((start + timedelta(minutes=20)).timestamp())]
    assert last.range_over_atr == pytest.approx(1.0, rel=1e-6)
    assert last.wick_over_body == pytest.approx((0.0020 - 0.0002) / 0.0002, rel=1e-6)
