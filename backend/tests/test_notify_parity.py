"""Telegram and the dashboard share one evaluation path. Telegram posts exactly what the final
signal says, fails closed, and never posts the same signal twice, even across a restart."""

from __future__ import annotations

import sqlite3

import pytest

from app import dashboard as dash
from app.dashboard import build_dashboard
from app.notify.service import Notifier, NotifyConfig
from app.storage.bars import SecondBarRepository

T0 = 1797609000
ASSET = 1861
SIGNAL_MINUTE_END = T0 + 3360  # the signal minute ends here; its signal second is one less
NOW = T0 + 3365  # five seconds after the minute closed: inside the signal age limit


class Sender:
    def __init__(self, fail_always: bool = False) -> None:
        self.sent: list[str] = []
        self._fail_always = fail_always

    def send(self, text: str) -> int:
        if self._fail_always:
            raise dash_telegram_error()
        self.sent.append(text)
        return 1000 + len(self.sent)


def dash_telegram_error():
    from app.notify.telegram import TelegramError

    return TelegramError("simulated failure")


def _status(sid: str, direction: str) -> dict:
    return {"strategy_id": sid, "name": sid, "status": "AVAILABLE", "direction": direction,
            "reason": None, "fired": [], **dash._telemetry(sid, direction)}


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    SecondBarRepository(conn)  # applies every migration, including the delivery status
    yield conn
    conn.close()


@pytest.fixture
def agreeing(monkeypatch):
    """Every strategy agrees on a live feed; the combined sample is set per test."""
    monkeypatch.setattr(dash, "feed_status", lambda *_a, **_k: {"state": "LIVE"})
    monkeypatch.setattr(dash, "strategy_1_status", lambda *_a, **_k: _status("strategy_1", "BUY"))
    monkeypatch.setattr(dash, "fibo_status", lambda *_a: _status("strategy_2", "BUY"))
    monkeypatch.setattr(dash, "family_status", lambda _c, _t, sid: _status(sid, "BUY"))
    monkeypatch.setattr(dash, "_last_closed_minute_end", lambda _m: SIGNAL_MINUTE_END)
    return monkeypatch


def _sample(monkeypatch, value):
    monkeypatch.setattr(dash, "probability_block", lambda *_a, **_k: {
        "value": value, "statistic": "lower_95_bound" if value is not None else None,
        "reason": "validated" if value is not None else "not validated", "strategy_1_decided": 0})


def _notifier(db, sender, snapshot=None, clock=NOW):
    snap = snapshot or (lambda now: build_dashboard(None, ASSET, "M1", "3m", now, 4))
    return Notifier(db, NotifyConfig(active_id=ASSET, expiry_seconds=180), sender,
                    snapshot=snap, clock=lambda: clock)


def test_unvalidated_final_signal_posts_nothing_even_when_every_strategy_agrees(db, agreeing):
    _sample(agreeing, None)
    assert build_dashboard(None, ASSET, "M1", "3m", NOW, 4)["final_signal"]["direction"] is None
    sender = Sender()
    assert _notifier(db, sender).step() == []
    assert sender.sent == []


def test_validated_final_signal_posts_exactly_what_the_dashboard_shows_once(db, agreeing):
    _sample(agreeing, 0.61)
    shown = build_dashboard(None, ASSET, "M1", "3m", NOW, 4)["final_signal"]
    assert shown["direction"] == "BUY" and shown["failed_gate"] is None
    sender = Sender()
    notifier = _notifier(db, sender)
    assert len(notifier.step()) == 1
    assert "SIGNAL  BUY" in sender.sent[0] and "5 buy, 0 sell" in sender.sent[0]
    assert notifier.step() == []  # the same signal is never posted twice
    assert len(sender.sent) == 1


def test_a_malformed_payload_with_a_failed_gate_still_posts_nothing(db):
    def bad(now):
        return {"feed": {"state": "LIVE"},
                "final_signal": {"direction": "BUY", "failed_gate": "no_strong_veto",
                                 "minute_end": SIGNAL_MINUTE_END},
                "consensus": {"buy": 3, "sell": 2, "neutral": 0, "total_groups": 5,
                              "threshold": 4},
                "strategies": []}
    sender = Sender()
    assert _notifier(db, sender, snapshot=bad).step() == []
    assert sender.sent == []


def test_a_restart_does_not_post_an_existing_signal_again(db, agreeing):
    _sample(agreeing, 0.61)
    first = Sender()
    _notifier(db, first).step()
    assert len(first.sent) == 1
    second = Sender()  # a new process: its in-memory memory is empty
    assert _notifier(db, second).step() == []
    assert second.sent == []


def test_a_dead_letter_is_not_retried_after_a_restart(db, agreeing):
    _sample(agreeing, 0.61)
    failing = Sender(fail_always=True)
    notifier = _notifier(db, failing)
    for _ in range(5):
        notifier.step()
    assert db.execute("SELECT status FROM telegram_deliveries").fetchone()[0] == "FAILED"
    healthy = Sender()
    assert _notifier(db, healthy).step() == []
    assert healthy.sent == []
