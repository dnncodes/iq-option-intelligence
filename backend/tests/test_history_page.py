"""The emitter reader and the signal-history reader behind the two pages."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.config import get_settings
from app.emitted import STALE_AFTER_MINUTES, read_emitted, slot_states
from app.history import UNAVAILABLE, read_history, summarise_counts
from app.main import create_app
from app.storage.migrations import apply_migrations

NOW = datetime(2026, 12, 20, 14, 9, tzinfo=UTC)


def emitter_payload(candle_open: datetime, held_rate: float = 0.4969) -> dict:
    return {
        "generated_utc": NOW.isoformat(),
        "strategies_evaluated": ["strategy_1", "strategy_3", "strategy_4", "strategy_2_proposed"],
        "strategies_blocked": {"strategy_2": "not evaluated by the emitter"},
        "signal": {
            "family": "strategy_4.bear_down", "direction": "SELL", "instrument_id": 2417,
            "decision_candle_open_utc": candle_open.isoformat(), "expiry_minutes": 3,
            "passes_pass_mark": False, "family_is_proposed": False, "holm_adjusted_p": 1.0,
            "training": {"decided": 70115, "wins": 35251, "rate": 0.5028,
                         "wilson95": [0.4991, 0.5065]},
            "held_out": {"decided": 84048, "wins": 41764, "rate": held_rate,
                         "wilson95": [0.4935, 0.5003]},
            "ev_per_unit": None, "combined_admitted_families": 0,
        },
        "note": "Best-available signal.",
    }


def write(tmp_path, payload) -> object:
    path = tmp_path / "latest-signal.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# ---- emitter reader -------------------------------------------------------------------------

def test_missing_file_is_unavailable_not_an_empty_signal(tmp_path):
    out = read_emitted(tmp_path / "absent.json", NOW)
    assert out["available"] is False
    assert "emitter" in out["reason"]
    assert "signal" not in out


def test_damaged_file_is_reported_not_raised(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    out = read_emitted(path, NOW)
    assert out["available"] is False
    assert "JSONDecodeError" in out["reason"]


def test_slots_follow_the_emitters_own_lists():
    slots = {s["strategy_id"]: s for s in slot_states(emitter_payload(NOW))}
    assert slots["strategy_1"]["state"] == "IN_EMITTER"
    assert slots["strategy_2"]["state"] == "BLOCKED"
    assert slots["strategy_2"]["reason"] == "not evaluated by the emitter"
    assert slots["strategy_2"]["reason"] == "not evaluated by the emitter"
    assert slots["strategy_5"]["state"] == "NOT_EVALUATED"
    assert len(slots) == 7


def test_stale_candidate_is_not_actionable_and_says_why(tmp_path):
    # Candle opened 35 minutes before NOW: closed 34 minutes ago, past the 15-minute limit.
    path = write(tmp_path, emitter_payload(NOW - timedelta(minutes=35)))
    sig = read_emitted(path, NOW, {2417: "EURUSD-OTC"})["signal"]
    assert sig["symbol"] == "EURUSD-OTC"
    assert sig["decision_candle_age_minutes"] == 34.0
    assert sig["stale"] is True
    assert sig["actionable"] is False
    text = " ".join(sig["reasons"])
    assert "49.7%" in text and "pass mark" in text and "34 min" in text and "Payout" in text


def test_age_is_measured_at_request_time_not_at_emit_time(tmp_path):
    path = write(tmp_path, emitter_payload(NOW - timedelta(minutes=35)))
    later = NOW + timedelta(minutes=10)
    assert read_emitted(path, later)["signal"]["decision_candle_age_minutes"] == 44.0
    assert STALE_AFTER_MINUTES == 15.0


def test_statistics_are_passed_through_unchanged(tmp_path):
    path = write(tmp_path, emitter_payload(NOW - timedelta(minutes=2)))
    sig = read_emitted(path, NOW)["signal"]
    assert sig["held_out"] == {"decided": 84048, "wins": 41764, "rate": 0.4969,
                               "interval": [0.4935, 0.5003]}
    assert sig["training"]["decided"] == 70115


def test_a_malformed_rate_block_becomes_none_not_a_number(tmp_path):
    payload = emitter_payload(NOW)
    payload["signal"]["held_out"] = {"decided": "many", "rate": 0.9}
    assert read_emitted(write(tmp_path, payload), NOW)["signal"]["held_out"] is None


def test_no_signal_in_file_keeps_slots_and_a_null_signal(tmp_path):
    payload = emitter_payload(NOW)
    payload["signal"] = None
    out = read_emitted(write(tmp_path, payload), NOW)
    assert out["available"] is True and out["signal"] is None
    assert len(out["slots"]) == 7


# ---- history reader -------------------------------------------------------------------------

def history_db(path):
    conn = sqlite3.connect(str(path), isolation_level=None)
    apply_migrations(conn)
    conn.execute("INSERT INTO instruments (instrument_id, canonical_symbol, display_name, category,"
                 " provider, provider_identifier, last_verified_at, is_available)"
                 " VALUES (1861, 'EURUSD-op', 'x', 'UNVERIFIED', 'iq', '1861',"
                 " '2026-12-20T00:00:00Z', 1)")
    return conn


def post(conn, key, kind, second, direction="BUY", outcome=None, strategy="strategy_1", inst=1861):
    conn.execute(
        "INSERT INTO telegram_deliveries (delivery_key, kind, instrument_id, strategy_id,"
        " signal_second, expiry_seconds, direction, outcome, telegram_message_id)"
        " VALUES (?, ?, ?, ?, ?, 180, ?, ?, 1)",
        (key, kind, inst, strategy, second, direction, outcome))


def test_counts_exclude_ties_and_unresolved_from_the_win_rate():
    s = summarise_counts(wins=6, losses=3, ties=2, unresolved=1, pending=4)
    assert s["signals"] == 16 and s["decided"] == 9
    assert s["win_rate"] == 6 / 9
    assert s["validated"] is False
    lo, hi = s["interval"]
    assert 0 < lo < s["win_rate"] < hi < 1


def test_no_decided_trades_means_no_rate_and_no_interval():
    s = summarise_counts(0, 0, 0, 0, 3)
    assert s["win_rate"] is None and s["interval"] is None and s["validated"] is False


def test_validated_only_at_the_sample_floor():
    floor = summarise_counts(0, 0, 0, 0, 0)["min_decided"]
    assert summarise_counts(floor, 0, 0, 0, 0)["validated"] is True
    assert summarise_counts(floor - 1, 0, 0, 0, 0)["validated"] is False


def test_empty_log_reports_zero_and_names_what_is_unavailable(tmp_path):
    body = read_history(history_db(tmp_path / "h.db"))
    assert body["summary"]["signals"] == 0 and body["entries"] == []
    assert body["unavailable"] == UNAVAILABLE
    assert "stake" not in json.dumps(body["entries"])


def test_result_rows_resolve_their_signal_and_unmatched_ones_stay_pending(tmp_path):
    conn = history_db(tmp_path / "h.db")
    post(conn, "s1", "SIGNAL", 1000)
    post(conn, "r1", "RESULT", 1000, outcome="WIN")
    post(conn, "s2", "SIGNAL", 2000, direction="SELL")
    post(conn, "r2", "RESULT", 2000, direction="SELL", outcome="LOSS")
    post(conn, "s3", "SIGNAL", 3000)  # no result yet
    post(conn, "r9", "RESULT", 1000, direction="SELL", outcome="WIN")  # different direction: no match
    body = read_history(conn)
    assert [e["outcome"] for e in body["entries"]] == ["PENDING", "LOSS", "WIN"]
    assert body["entries"][0]["symbol"] == "EURUSD-op"
    assert body["summary"]["wins"] == 1 and body["summary"]["losses"] == 1
    assert body["summary"]["pending"] == 1 and body["total"] == 3


def test_summary_covers_every_signal_even_when_the_page_is_limited(tmp_path):
    conn = history_db(tmp_path / "h.db")
    for i in range(7):
        post(conn, f"s{i}", "SIGNAL", 1000 + i)
        post(conn, f"r{i}", "RESULT", 1000 + i, outcome="WIN")
    body = read_history(conn, limit=3, offset=0)
    assert len(body["entries"]) == 3 and body["summary"]["signals"] == 7
    assert body["entries"][0]["time"] > body["entries"][-1]["time"]  # newest first
    assert read_history(conn, limit=3, offset=6)["entries"][0]["key"] == "s0"


def test_unknown_instrument_falls_back_to_its_id(tmp_path):
    conn = history_db(tmp_path / "h.db")
    conn.execute("PRAGMA foreign_keys = OFF")
    post(conn, "s1", "SIGNAL", 1000, inst=9999)
    assert read_history(conn)["entries"][0]["symbol"] == "9999"


# ---- endpoints ------------------------------------------------------------------------------

def client_for(tmp_path, monkeypatch, payload=None):
    db = tmp_path / "api.db"
    history_db(db).close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db.as_posix()}")
    get_settings.cache_clear()
    path = write(tmp_path, payload) if payload is not None else tmp_path / "none.json"
    return TestClient(create_app(emitted_path=path))


def test_history_endpoint_returns_log_and_feed(tmp_path, monkeypatch):
    body = client_for(tmp_path, monkeypatch).get("/api/history?asset=1861").json()
    assert body["summary"]["signals"] == 0
    assert body["feed"]["state"] == "NO_DATA"
    get_settings.cache_clear()


def test_history_endpoint_validates_parameters(tmp_path, monkeypatch):
    client = client_for(tmp_path, monkeypatch)
    assert client.get("/api/history?limit=0").status_code == 422
    assert client.get("/api/history?limit=501").status_code == 422
    assert client.get("/api/history?offset=-1").status_code == 422
    get_settings.cache_clear()


def test_emitted_endpoint_serves_the_file_and_the_symbol(tmp_path, monkeypatch):
    payload = emitter_payload(datetime.now(UTC) - timedelta(minutes=3))
    payload["signal"]["instrument_id"] = 1861
    body = TestClient.get(client_for(tmp_path, monkeypatch, payload), "/api/emitted").json()
    assert body["available"] is True
    assert body["signal"]["symbol"] == "EURUSD-op"
    assert body["signal"]["actionable"] is False
    get_settings.cache_clear()


def test_emitted_endpoint_without_a_file_says_so(tmp_path, monkeypatch):
    body = client_for(tmp_path, monkeypatch).get("/api/emitted").json()
    assert body["available"] is False
    get_settings.cache_clear()


def test_history_and_emitted_answer_503_when_database_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'none.db').as_posix()}")
    get_settings.cache_clear()
    client = TestClient(create_app())
    for path in ("/api/history", "/api/emitted"):
        assert client.get(path).status_code == 503
    get_settings.cache_clear()
