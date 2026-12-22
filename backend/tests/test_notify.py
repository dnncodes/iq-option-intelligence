import sqlite3
from datetime import UTC, datetime

import httpx
import pytest

from app.config import Settings
from app.contracts.models import DataQuality, Direction, MarketCategory, StrategyResult
from app.evaluation.outcomes import Outcome
from app.notify.messages import result_message, signal_message
from app.notify.service import Notifier, NotifyConfig
from app.notify.telegram import TelegramBot, TelegramError
from app.storage.bars import SecondBarRepository

T0 = 1797609000
ASSET = 1861
# Obviously fake test value in the Telegram token format; never a real credential.
FAKE_TOKEN = "123456789:AAFakeTokenValueForTestsOnly_123"  # noqa: S105


class FakeSender:
    def __init__(self, fail_times: int = 0, fail_always: bool = False) -> None:
        self.sent: list[str] = []
        self._fail_times = fail_times
        self._fail_always = fail_always

    def send(self, text: str) -> int:
        if self._fail_always or self._fail_times > 0:
            self._fail_times -= 1
            raise TelegramError("simulated failure")
        self.sent.append(text)
        return 1000 + len(self.sent)


def make_db(tmp_path, minutes=60):
    conn = sqlite3.connect(str(tmp_path / "n.db"), isolation_level=None)
    SecondBarRepository(conn)
    conn.execute("INSERT INTO instruments (instrument_id, canonical_symbol, display_name, category,"
                 " provider, provider_identifier, last_verified_at, is_available) VALUES (1861,"
                 " 'EURUSD-op', 'EUR/USD', 'UNVERIFIED', 'iq-option', '1861',"
                 " '2026-12-18T00:00:00Z', 1)")
    rows = []
    price = 1.1
    for s in range(minutes * 60):
        new = price + (0.0002 if (s // 30) % 2 == 0 else -0.0002)
        rows.append((ASSET, T0 + s, price, max(price, new), min(price, new), new, None, "closed"))
        price = new
    # One transaction: autocommit would fsync every row and take minutes on Windows.
    conn.execute("BEGIN")
    conn.executemany(
        "INSERT INTO second_bars (instrument_id, second, open, high, low, close, volume, phase)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.execute("COMMIT")
    return conn


def fake_result(candle_open: int, direction=Direction.BUY, validity=True):
    return StrategyResult(
        strategy_id="strategy_1", strategy_name="x", strategy_version="1.0.0",
        instrument_id=ASSET, market_category=MarketCategory.SPOT, timeframe="M1",
        candle_timestamp=datetime.fromtimestamp(candle_open, tz=UTC),
        calculation_timestamp=datetime.fromtimestamp(candle_open + 60, tz=UTC),
        direction=direction, signal_state="ACTIVE" if validity else "INACTIVE",
        confirmation_status="NOT_APPLICABLE", rejection_reasons=(), validity=validity,
        data_quality=DataQuality.HEALTHY, strategy_score=None,
    )


def snapshot_from(result, now):
    """A dashboard-shaped payload: the notifier reads only this, never a strategy directly."""
    valid = result is not None and result.validity and result.direction in (
        Direction.BUY, Direction.SELL)
    live = now - (T0 + 3599) <= 60  # the test feed's last second is T0 + 3599
    return {
        "feed": {"state": "LIVE" if live else "STALE"},
        "final_signal": {
            "direction": result.direction.value if valid else None,
            "failed_gate": None if valid else "coverage",
            "minute_end": int(result.candle_timestamp.timestamp()) + 60 if valid else None,
        },
        "consensus": {"buy": 3, "sell": 0, "neutral": 2, "total_groups": 5, "threshold": 4},
        "strategies": [{"name": "Strategy 1", "status": "AVAILABLE", "direction": "BUY"}],
    }


def notifier_for(conn, sender, now, monkeypatch, result):
    clock = {"now": now}
    n = Notifier(conn, NotifyConfig(active_id=ASSET, expiry_seconds=180), sender,
                 snapshot=lambda t: snapshot_from(result, t), clock=lambda: clock["now"])
    return n, clock


# --- messages -----------------------------------------------------------------

def test_signal_message_states_facts_and_claims_no_win_rate():
    text = signal_message(instrument="EURUSD-op", strategy_name="S1", direction="BUY",
                          expiry_seconds=180, signal_second=T0 + 659)
    assert text.startswith("SIGNAL  BUY") and "3 minutes" in text
    assert "This is a signal, not a guarantee." in text and "not validated" in text
    assert "%" not in text
    closed = datetime.fromtimestamp(T0 + 659, tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    assert f"Signal bar  {closed}" in text


def test_result_messages_for_win_and_no_result():
    win = result_message(instrument="E", strategy_name="S", direction="SELL", expiry_seconds=180,
                         signal_second=T0, outcome=Outcome.WIN, entry_price=1.1, exit_price=1.0999)
    assert win.startswith("RESULT  WIN") and "1.100000" in win
    none = result_message(instrument="E", strategy_name="S", direction="SELL", expiry_seconds=180,
                          signal_second=T0, outcome=Outcome.UNRESOLVED, entry_price=None,
                          exit_price=None)
    assert "NO RESULT" in none and "Entry" not in none


# --- posting behaviour ----------------------------------------------------------

def test_dry_run_logs_but_writes_and_sends_nothing(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    n, _ = notifier_for(conn, None, T0 + 3365, monkeypatch, fake_result(T0 + 3300))
    first = n.step()
    again = n.step()
    assert len(first) == 1 and first[0].startswith("SIGNAL  BUY")
    assert again == [], "the same signal must not be logged twice"
    assert conn.execute("SELECT COUNT(*) FROM telegram_deliveries").fetchone()[0] == 0
    conn.close()


def test_live_signal_is_posted_once_and_recorded(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender()
    n, _ = notifier_for(conn, sender, T0 + 3365, monkeypatch, fake_result(T0 + 3300))
    n.step()
    n.step()
    assert len(sender.sent) == 1
    rows = conn.execute("SELECT kind, direction, telegram_message_id FROM telegram_deliveries").fetchall()
    assert rows == [("SIGNAL", "BUY", 1001)]
    conn.close()


def test_result_is_posted_after_expiry_with_the_outcome(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender()
    n, clock = notifier_for(conn, sender, T0 + 3365, monkeypatch, fake_result(T0 + 3300))
    n.step()
    clock["now"] = T0 + 3542  # after the exit bar at T0+3540
    n.step()
    n.step()
    assert len(sender.sent) == 2
    assert sender.sent[1].startswith("RESULT  ") and "NO RESULT" not in sender.sent[1]
    kinds = [r[0] for r in conn.execute("SELECT kind FROM telegram_deliveries ORDER BY rowid")]
    assert kinds == ["SIGNAL", "RESULT"]
    conn.close()


def test_stale_signal_is_skipped_never_backfilled(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender()
    n, _ = notifier_for(conn, sender, T0 + 3599 + 5, monkeypatch, fake_result(T0 + 60))
    assert n.step() == []
    assert sender.sent == []
    conn.close()


def test_no_signal_is_posted_while_the_feed_is_not_live(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender()
    n, _ = notifier_for(conn, sender, T0 + 3599 + 600, monkeypatch, fake_result(T0 + 600))
    assert n.step() == []
    assert sender.sent == []
    conn.close()


def test_invalid_or_neutral_results_never_post(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender()
    for result in (fake_result(T0 + 600, validity=False),
                   fake_result(T0 + 600, direction=Direction.NEUTRAL)):
        n, _ = notifier_for(conn, sender, T0 + 3599 + 5, monkeypatch, result)
        assert n.step() == []
    assert sender.sent == []
    conn.close()


def test_failed_delivery_is_retried_then_recorded_once(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender(fail_times=1)
    n, _ = notifier_for(conn, sender, T0 + 3365, monkeypatch, fake_result(T0 + 3300))
    assert n.step() == []
    assert conn.execute("SELECT COUNT(*) FROM telegram_deliveries").fetchone()[0] == 0
    assert len(n.step()) == 1
    assert n.step() == []
    assert len(sender.sent) == 1
    conn.close()


def test_gives_up_after_max_attempts_without_recording(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender(fail_always=True)
    n, _ = notifier_for(conn, sender, T0 + 3365, monkeypatch, fake_result(T0 + 3300))
    for _ in range(10):
        n.step()
    # Dead letter: the signal is kept as FAILED with its last error, so it is never retried
    # and an operator can see it.
    row = conn.execute("SELECT status, last_error, kind FROM telegram_deliveries").fetchone()
    assert row[0] == "FAILED" and row[2] == "SIGNAL"
    assert "simulated failure" in row[1]
    assert len(sender.sent) == 0
    conn.close()


def test_missing_exit_bar_waits_then_reports_no_result(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    sender = FakeSender()
    signal_candle = T0 + 3540  # the last stored candle: its exit falls past the data
    n, clock = notifier_for(conn, sender, T0 + 3599 + 5, monkeypatch, fake_result(signal_candle))
    n.step()
    exit_second = signal_candle + 60 + 180
    clock["now"] = exit_second + 5
    n.step()
    assert len(sender.sent) == 1, "result must wait for the grace period"
    clock["now"] = exit_second + 601
    n.step()
    assert len(sender.sent) == 2 and "NO RESULT" in sender.sent[1]
    conn.close()


# --- Telegram client ------------------------------------------------------------

def bot_with(handler, sleeps):
    return TelegramBot(FAKE_TOKEN, "-1001234567890", transport=httpx.MockTransport(handler),
                       sleep=sleeps.append)


def test_send_returns_message_id_and_posts_chat_id():
    seen = {}

    def handler(request):
        seen["data"] = dict(httpx.QueryParams(request.content.decode()))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    assert bot_with(handler, []).send("hello") == 42
    assert seen["data"]["chat_id"] == "-1001234567890"


def test_rate_limit_is_retried_honouring_retry_after():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, json={"ok": False, "description": "Too Many Requests"},
                                  headers={"Retry-After": "7"})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 5}})

    assert bot_with(handler, sleeps).send("x") == 5
    assert sleeps == [7.0]


def test_errors_never_contain_the_token():
    def refused(request):
        return httpx.Response(400, json={"ok": False, "description": "chat not found"})

    with pytest.raises(TelegramError) as refused_exc:
        bot_with(refused, []).send("x")
    assert FAKE_TOKEN not in str(refused_exc.value)
    assert "chat not found" in str(refused_exc.value)

    def network(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")

    with pytest.raises(TelegramError) as network_exc:
        bot_with(network, []).send("x")
    assert FAKE_TOKEN not in str(network_exc.value)
    assert "ConnectError" in str(network_exc.value)


def test_malformed_token_is_rejected_without_echoing_it():
    with pytest.raises(ValueError) as exc:
        TelegramBot("not-a-token-but-secret-looking", "-1")
    assert "not-a-token" not in str(exc.value)


# --- settings ---------------------------------------------------------------------

def test_telegram_is_off_by_default():
    assert Settings(_env_file=None).telegram_enabled is False


def test_chat_id_must_be_numeric():
    with pytest.raises(ValueError):
        Settings(_env_file=None, telegram_chat_id="my-channel")


def test_enabling_telegram_requires_token_and_chat():
    with pytest.raises(ValueError):
        Settings(_env_file=None, telegram_enabled=True, telegram_chat_id="-100123")
