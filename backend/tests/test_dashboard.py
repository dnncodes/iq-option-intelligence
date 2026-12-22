import random
import sqlite3

from fastapi.testclient import TestClient

from app.config import get_settings
from app.dashboard import build_dashboard, consensus, expiration_seconds
from app.market.candles import SecondBar
from app.storage.bars import SecondBarRepository

T0 = 1797609000
ASSET = 1861


def seeded_db(path, minutes, skip_minutes=()):
    conn = sqlite3.connect(str(path), isolation_level=None)
    repo = SecondBarRepository(conn)
    rng = random.Random(3)  # noqa: S311 - synthetic test data, not security
    price, bars = 1.0, []
    for m in range(minutes):
        if m in skip_minutes:
            continue
        for s in range(60):
            t = T0 + m * 60 + s
            new = price + rng.uniform(-0.0004, 0.0004)
            bars.append(SecondBar(active_id=ASSET, second=t, open=round(price, 6),
                                  high=round(max(price, new) + 1e-5, 6),
                                  low=round(min(price, new) - 1e-5, 6), close=round(new, 6),
                                  volume=None, phase="closed"))
            price = new
    repo.upsert_many(bars)
    return conn


def status_of(d, sid):
    return next(s for s in d["strategies"] if s["strategy_id"] == sid)


def test_empty_database_states_every_gap_honestly():
    d = build_dashboard(None, ASSET, "M1", "3m", T0, 5)
    assert d["feed"]["state"] == "NO_DATA"
    assert status_of(d, "strategy_1")["status"] == "INSUFFICIENT_DATA"
    assert status_of(d, "strategy_2")["status"] == "INSUFFICIENT_DATA"
    for sid in (f"strategy_{i}" for i in range(3, 8)):
        assert status_of(d, sid)["status"] == "INSUFFICIENT_DATA"
    assert d["consensus"]["state"] == "NO_CONSENSUS"
    assert d["final_signal"]["probability"]["value"] is None
    assert d["top_opportunities"]["items"] == []


def test_contiguous_history_makes_strategy_1_available_but_no_consensus(tmp_path):
    conn = seeded_db(tmp_path / "a.db", minutes=60)
    last = T0 + 60 * 60 - 1
    d = build_dashboard(conn, ASSET, "M1", "3m", last + 5, 5)
    s1 = status_of(d, "strategy_1")
    assert s1["status"] == "AVAILABLE"
    assert s1["direction"] in ("BUY", "SELL", "NEUTRAL")
    assert d["feed"]["state"] == "LIVE"
    available = [s for s in d["strategies"] if s["status"] == "AVAILABLE"]
    assert d["consensus"]["available"] == len(available)
    assert status_of(d, "strategy_2")["status"] in ("INSUFFICIENT_DATA", "AVAILABLE")
    assert d["consensus"]["state"] in ("CONSENSUS", "NO_CONSENSUS")
    assert d["final_signal"]["probability"]["value"] is None
    conn.close()


def test_a_gap_inside_the_window_blocks_strategy_1(tmp_path):
    conn = seeded_db(tmp_path / "gap.db", minutes=60, skip_minutes={55})
    last = T0 + 60 * 60 - 1
    d = build_dashboard(conn, ASSET, "M1", "3m", last + 5, 5)
    s1 = status_of(d, "strategy_1")
    assert s1["status"] == "INSUFFICIENT_DATA"
    assert "no gap" in s1["reason"]
    conn.close()


def test_a_silent_feed_is_marked_stale(tmp_path):
    conn = seeded_db(tmp_path / "stale.db", minutes=60)
    last = T0 + 60 * 60 - 1
    d = build_dashboard(conn, ASSET, "M1", "3m", last + 600, 5)
    assert d["feed"]["state"] == "STALE"
    assert d["feed"]["age_seconds"] == 600
    conn.close()


def test_consensus_needs_threshold_groups_and_no_strong_veto():
    def v(group, direction):
        return {"status": "AVAILABLE", "group": group, "direction": direction}
    four_buy = [v("a", "BUY"), v("b", "BUY"), v("c", "BUY"), v("d", "BUY"), v("e", "NEUTRAL"),
                v("f", "SELL")]
    assert consensus(four_buy, 3)["direction"] == "BUY"
    veto = [v("a", "BUY"), v("b", "BUY"), v("c", "BUY"), v("d", "SELL"), v("e", "SELL"),
            v("f", "NEUTRAL")]
    blocked = consensus(veto, 3)
    assert blocked["state"] == "NO_CONSENSUS" and blocked["direction"] is None
    assert consensus(veto, 3, max_opposing=2)["direction"] == "BUY"
    assert consensus([v("a", "BUY")] * 2, 3)["reason"] is not None  # below coverage
    assert consensus([], 3)["state"] == "NO_CONSENSUS"


def test_expiration_parsing_and_rejection():
    assert expiration_seconds("3m") == 180
    assert expiration_seconds("10m") == 600
    for bad in ("3", "3h", "m", "x1m"):
        try:
            expiration_seconds(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} should be rejected")


def test_api_validates_parameters_and_reads_the_database(tmp_path, monkeypatch):
    db = tmp_path / "api.db"
    seeded_db(db, minutes=60).close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db.as_posix()}")
    get_settings.cache_clear()
    from app.main import create_app
    client = TestClient(create_app())
    assert client.get("/api/dashboard?timeframe=M3").status_code == 422
    assert client.get("/api/dashboard?expiration=4m").status_code == 422
    assert client.get("/api/dashboard?asset=0").status_code == 422
    body = client.get("/api/dashboard?asset=1861&timeframe=M1&expiration=3m").json()
    assert status_of(body, "strategy_1")["status"] in ("AVAILABLE", "INSUFFICIENT_DATA")
    perf = client.get("/api/performance?expiration=3m").json()
    assert perf["summary"]["decided"] >= 0
    get_settings.cache_clear()


# --- regression tests for the review findings ---------------------------------

from app import dashboard as dash_module  # noqa: E402
from app.config import BACKEND_ROOT, sqlite_path  # noqa: E402


def test_relative_database_path_resolves_from_backend_not_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # a different working directory must not change the file
    assert sqlite_path("sqlite:///./data/iq_intelligence.db") == \
        (BACKEND_ROOT / "data" / "iq_intelligence.db").resolve()
    absolute = tmp_path / "x.db"
    assert sqlite_path(f"sqlite:///{absolute.as_posix()}") == absolute


def test_non_sqlite_url_is_rejected():
    try:
        sqlite_path("postgresql://host/db")
    except ValueError:
        return
    raise AssertionError("non-sqlite URLs must be rejected")


def test_open_readonly_refuses_to_create_a_missing_database(tmp_path):
    missing = tmp_path / "absent.db"
    try:
        dash_module.open_readonly(f"sqlite:///{missing.as_posix()}")
    except dash_module.DatabaseMissingError:
        assert not missing.exists(), "a read must never create the database file"
        return
    raise AssertionError("missing database must raise, not return empty data")


def test_api_answers_503_when_database_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'none.db').as_posix()}")
    get_settings.cache_clear()
    from app.main import create_app
    client = TestClient(create_app())
    for path in ("/api/dashboard", "/api/performance"):
        response = client.get(path)
        assert response.status_code == 503, path
        assert "not found" in response.json()["detail"]
    get_settings.cache_clear()


def _all_buy(monkeypatch):
    def available_buy(sid):
        return {"strategy_id": sid, "name": sid, "status": "AVAILABLE",
                "direction": "BUY", "reason": None}
    monkeypatch.setattr(dash_module, "family_status", lambda _c, _t, sid: available_buy(sid))
    monkeypatch.setattr(dash_module, "strategy_1_status",
                        lambda *_a, **_k: available_buy("strategy_1"))


def test_final_signal_is_withheld_when_the_feed_is_stale(tmp_path, monkeypatch):
    _all_buy(monkeypatch)
    conn = seeded_db(tmp_path / "s.db", minutes=60)
    last = T0 + 60 * 60 - 1
    stale = build_dashboard(conn, ASSET, "M1", "3m", last + 600, 5)
    assert stale["consensus"]["direction"] == "BUY"
    assert stale["final_signal"]["direction"] is None
    assert stale["final_signal"]["state"] == "FEED_NOT_LIVE"
    live = build_dashboard(conn, ASSET, "M1", "3m", last + 5, 5)
    assert live["final_signal"]["direction"] is None  # not validated, so never a final BUY
    assert live["final_signal"]["state"] == "NOT_VALIDATED"
    conn.close()


# --- regression tests for the nit findings -------------------------------------

def test_history_cache_recomputes_only_when_new_bars_arrive(tmp_path, monkeypatch):
    conn = seeded_db(tmp_path / "cache.db", minutes=60)
    calls = []
    real = dash_module.history_summary

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(dash_module, "history_summary", counting)
    first = dash_module.cached_history_summary(conn, ASSET, 180)
    second = dash_module.cached_history_summary(conn, ASSET, 180)
    assert len(calls) == 1, "unchanged database must reuse the cached summary"
    assert first == second
    last = T0 + 60 * 60 - 1
    SecondBarRepository(conn).upsert_many([SecondBar(
        active_id=ASSET, second=last + 1, open=1.0, high=1.0, low=1.0, close=1.0,
        volume=None, phase="closed")])
    dash_module.cached_history_summary(conn, ASSET, 180)
    assert len(calls) == 2, "a new stored bar must invalidate the cache"
    conn.close()


def test_probability_is_withheld_even_with_200_decided_trades(tmp_path, monkeypatch):
    from app.evaluation.stats import Summary
    monkeypatch.setattr(dash_module, "history_summary",
                        lambda *a, **k: Summary(180, wins=150, losses=60))
    conn = seeded_db(tmp_path / "prob.db", minutes=60)
    d = build_dashboard(conn, ASSET, "M1", "3m", T0 + 60 * 60 + 5, 5)
    p = d["final_signal"]["probability"]
    # Strategy 1 history must not unlock the combined probability. Only shadow trades of the
    # combined signal count, and none exist in this database.
    assert p["strategy_1_decided"] == 0
    assert p["value"] is None
    assert p["statistic"] == "lower_95_bound"
    assert "0 decided shadow trades" in p["reason"]
    conn.close()


def test_performance_endpoint_matches_direct_history_summary(tmp_path, monkeypatch):
    db = tmp_path / "perf.db"
    seeded_db(db, minutes=60).close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db.as_posix()}")
    get_settings.cache_clear()
    from app.main import create_app
    body = TestClient(create_app()).get("/api/performance?asset=1861&expiration=3m").json()
    conn = sqlite3.connect(str(db))
    expected = dash_module.history_summary(conn, ASSET, 180)
    conn.close()
    s = body["summary"]
    assert (s["decided"], s["wins"], s["losses"], s["ties"], s["unresolved"]) == (
        expected.decided, expected.wins, expected.losses, expected.ties, expected.unresolved)
    get_settings.cache_clear()


def test_a_bar_stamped_in_the_future_reports_how_far_this_clock_is_behind(tmp_path):
    from app.dashboard import feed_status

    conn = seeded_db(tmp_path / "d.db", minutes=2)
    last = T0 + 2 * 60 - 1
    behind = feed_status(conn, ASSET, last - 240)
    assert behind["clock_skew_seconds"] == 240 and behind["age_seconds"] == 0
    assert behind["state"] == "LIVE"
    on_time = feed_status(conn, ASSET, last + 5)
    assert on_time["clock_skew_seconds"] == 0 and on_time["age_seconds"] == 5


def test_no_data_reports_no_clock_skew(tmp_path):
    from app.dashboard import feed_status

    conn = seeded_db(tmp_path / "d.db", minutes=1)
    assert feed_status(conn, 999999, T0)["clock_skew_seconds"] == 0


def test_a_live_consensus_is_not_shown_as_a_final_direction(tmp_path, monkeypatch):
    # Every family agrees and the feed is live, but no combined signal is validated: no BUY.
    _all_buy(monkeypatch)
    conn = seeded_db(tmp_path / "v.db", minutes=60)
    last = T0 + 60 * 60 - 1
    d = build_dashboard(conn, ASSET, "M1", "3m", last + 5, 5)
    assert d["consensus"]["direction"] == "BUY"
    assert d["final_signal"]["direction"] is None
    assert d["final_signal"]["state"] == "NOT_VALIDATED"
    conn.close()
