"""Paper account: ledger rules, trader behaviour, the report, and a guard against broker code."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.paper.ledger import MIN_DECIDED_FOR_RATE, Totals, pnl_for, stake_for, summarise
from app.paper.report import paper_report
from app.paper.trader import MAX_SIGNAL_AGE_SECONDS, PaperConfig, PaperTrader
from app.storage.bars import SecondBarRepository

PKG = Path(__file__).resolve().parents[1] / "app" / "paper"
# A whole-minute decision candle, well away from any real market date.
D = 1_800_000_000 // 60 * 60
ACTIVE = 1861


# --- ledger -----------------------------------------------------------------------------------


def test_stake_is_percent_of_balance_rounded_to_cents() -> None:
    assert stake_for(10_000.0, 1.0) == 100.0
    assert stake_for(1_234.56, 1.0) == 12.35


def test_stake_zero_when_balance_too_small_or_inputs_invalid() -> None:
    assert stake_for(50.0, 1.0) == 0.0  # 0.50 is below the 1.00 minimum stake
    assert stake_for(0.0, 1.0) == 0.0
    assert stake_for(100.0, 0.0) == 0.0


def test_stake_never_exceeds_balance() -> None:
    assert stake_for(100.0, 500.0) == 100.0


@pytest.mark.parametrize(("outcome", "expected"),
                         [("WIN", 80.0), ("LOSS", -100.0), ("TIE", 0.0), ("UNRESOLVED", 0.0)])
def test_pnl_per_outcome(outcome: str, expected: float) -> None:
    assert pnl_for(outcome, 100.0, 0.80) == expected


def test_pnl_rejects_unknown_outcome() -> None:
    with pytest.raises(ValueError, match="unknown outcome"):
        pnl_for("MAYBE", 100.0, 0.8)


def test_summary_withholds_validation_below_the_floor() -> None:
    s = summarise(Totals(open=0, wins=60, losses=40, ties=0, unresolved=0, pnl=0.0))
    assert s["decided"] == 100
    assert s["win_rate"] == pytest.approx(0.6)
    assert s["validated"] is False
    assert s["interval"] is not None


def test_summary_validates_at_the_floor() -> None:
    s = summarise(Totals(0, MIN_DECIDED_FOR_RATE, 0, 0, 0, 0.0))
    assert s["validated"] is True


def test_summary_has_no_rate_without_decided_trades() -> None:
    s = summarise(Totals(open=1, wins=0, losses=0, ties=0, unresolved=0, pnl=0.0))
    assert s["win_rate"] is None
    assert s["interval"] is None


# --- trader -----------------------------------------------------------------------------------


def _signal(path: Path, *, direction: str = "BUY", decision: int = D, expiry: int = 3,
            pass_mark: bool = False, proposed: bool = True, instrument: int = ACTIVE) -> None:
    payload = {"signal": {
        "family": "strategy_5.td_reversal", "direction": direction, "instrument_id": instrument,
        "decision_candle_open_utc": datetime.fromtimestamp(decision, tz=UTC).isoformat(),
        "expiry_minutes": expiry, "passes_pass_mark": pass_mark, "family_is_proposed": proposed,
        "stale": False}}
    path.write_text(json.dumps(payload), encoding="utf-8")


def _candle(conn: sqlite3.Connection, ts: int, close: float, open_: float | None = None,
            instrument: int = ACTIVE) -> None:
    o = close if open_ is None else open_
    hi, lo = max(o, close) + 0.0001, min(o, close) - 0.0001
    conn.execute(
        "INSERT INTO candles_history (instrument_id, size, from_ts, open, high, low, close, "
        "volume, source) VALUES (?, 60, ?, ?, ?, ?, ?, 1.0, 'test')",
        (instrument, ts, o, hi, lo, close))


@pytest.fixture
def env(tmp_path: Path) -> tuple[sqlite3.Connection, Path]:
    conn = sqlite3.connect(str(tmp_path / "t.db"), isolation_level=None)
    SecondBarRepository(conn)  # applies every migration, including the paper tables
    return conn, tmp_path / "latest-signal.json"


def _trader(conn: sqlite3.Connection, path: Path, now: float) -> PaperTrader:
    return PaperTrader(conn, PaperConfig(), path, clock=lambda: now)


def test_fresh_signal_opens_one_trade_with_entry_from_candles(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)  # entry candle: its open is the entry price
    _signal(path)
    key = _trader(conn, path, D + 120).step()["opened"]
    assert key is not None
    row = conn.execute("SELECT status, stake, entry_price, passes_pass_mark, proposed "
                       "FROM paper_trades").fetchone()
    assert row == ("OPEN", 100.0, 1.1000, 0, 1)


def test_win_settles_for_buy_when_exit_is_higher(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _candle(conn, D + 180, 1.1010)  # exit: close at expiry, 3 minutes after the decision candle
    _signal(path)
    t = _trader(conn, path, D + 120)
    t.step()
    t.step()
    outcome, pnl = conn.execute("SELECT outcome, pnl FROM paper_trades").fetchone()
    assert (outcome, pnl) == ("WIN", 80.0)
    assert t.balance(1) == pytest.approx(10_080.0)


def test_loss_settles_for_sell_when_exit_is_higher(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _candle(conn, D + 180, 1.1010)
    _signal(path, direction="SELL")
    t = _trader(conn, path, D + 120)
    t.step()
    t.step()
    assert conn.execute("SELECT outcome, pnl FROM paper_trades").fetchone() == ("LOSS", -100.0)


def test_stale_signal_does_not_open(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _signal(path)
    late = D + 60 + MAX_SIGNAL_AGE_SECONDS + 1
    assert _trader(conn, path, late).step()["opened"] is None
    assert conn.execute("SELECT COUNT(*) FROM paper_trades").fetchone()[0] == 0


def test_signal_at_the_age_limit_still_opens(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _signal(path)
    edge = D + 60 + MAX_SIGNAL_AGE_SECONDS
    assert _trader(conn, path, edge).step()["opened"] is not None


@pytest.mark.parametrize("bad", [{"direction": "HOLD"}, {"expiry": 0}, {"expiry": 999}])
def test_invalid_signal_fields_do_not_open(env, bad: dict) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _signal(path, **bad)
    assert _trader(conn, path, D + 120).step()["opened"] is None


def test_damaged_file_does_not_open_or_raise(env) -> None:
    conn, path = env
    path.write_text("{not json", encoding="utf-8")
    assert _trader(conn, path, D + 120).step()["opened"] is None


def test_missing_entry_candle_waits(env) -> None:
    conn, path = env
    _signal(path)  # no candle stored at D+60 yet
    assert _trader(conn, path, D + 120).step()["opened"] is None


def test_one_open_trade_at_a_time(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _signal(path)
    t = _trader(conn, path, D + 120)
    t.step()
    _signal(path, decision=D + 60, direction="SELL")  # a different signal while one is open
    assert t.step()["opened"] is None
    assert conn.execute("SELECT COUNT(*) FROM paper_trades").fetchone()[0] == 1


def test_same_signal_is_never_traded_twice(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _candle(conn, D + 180, 1.1010)
    _signal(path)
    t = _trader(conn, path, D + 120)
    t.step()
    t.step()  # settles the first trade
    assert t.step()["opened"] is None
    assert conn.execute("SELECT COUNT(*) FROM paper_trades").fetchone()[0] == 1


def test_unresolved_waits_for_grace_then_settles_at_zero(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)  # no exit candle is ever stored
    _signal(path)
    t = _trader(conn, path, D + 120)
    t.step()
    exit_at = D + 180
    assert _trader(conn, path, exit_at + 300).step()["settled"] == 0  # still inside grace
    assert _trader(conn, path, exit_at + 601).step()["settled"] == 1
    assert conn.execute("SELECT outcome, pnl FROM paper_trades").fetchone() == (
        "UNRESOLVED", 0.0)


def test_pass_mark_flags_are_kept_not_reclassified(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _signal(path, pass_mark=True, proposed=False)
    _trader(conn, path, D + 120).step()
    assert conn.execute("SELECT passes_pass_mark, proposed FROM paper_trades").fetchone() == (
        1, 0)


# --- report -----------------------------------------------------------------------------------


def test_report_before_any_account_is_unavailable(env) -> None:
    conn, _ = env
    assert paper_report(conn)["available"] is False


def test_report_splits_pass_mark_trades_and_states_assumed_payout(env) -> None:
    conn, path = env
    _candle(conn, D + 60, 1.1000)
    _candle(conn, D + 180, 1.1010)
    _signal(path, pass_mark=True, proposed=False)
    t = _trader(conn, path, D + 120)
    t.step()
    t.step()
    r = paper_report(conn)
    assert r["available"] is True
    assert r["account"]["balance"] == pytest.approx(10_080.0)
    assert r["account"]["payout_note"].startswith("Assumed")
    assert r["pass_mark"]["wins"] == 1
    assert r["not_pass_mark"]["settled"] == 0
    assert r["overall"]["validated"] is False
    assert r["trades"][0]["passes_pass_mark"] is True


# --- guard: the paper code never reaches a broker ---------------------------------------------


def test_paper_package_has_no_broker_or_credential_access() -> None:
    forbidden = ("iqoption", "IQ_EMAIL", "IQ_PASSWORD", "IQ_SSID", "place_order", ".buy(",
                 ".sell(", "websocket", "httpx", "requests", "import socket")
    for source in PKG.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        hits = [f for f in forbidden if f in text]
        assert hits == [], f"{source.name} mentions {hits}"


def test_paper_route_is_registered_before_the_static_mount(tmp_path: Path) -> None:
    # Regression: a route added after the frontend mount is shadowed and answers 404.
    from app.main import create_app

    (tmp_path / "index.html").write_text("<!doctype html>", encoding="utf-8")
    app = create_app(frontend_dist=tmp_path)
    paths = [getattr(r, "path", None) for r in app.routes]
    mount_at = [i for i, r in enumerate(app.routes) if getattr(r, "name", None) == "frontend"]
    assert "/api/paper" in paths and mount_at
    assert paths.index("/api/paper") < mount_at[0]
