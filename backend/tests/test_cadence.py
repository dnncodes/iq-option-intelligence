"""The 15-minute cadence, the two tiers, and the isolation of the advisory ledger."""

import sqlite3

import pytest

from app import advisory, shadow_store
from app.advisory import CADENCE_SECONDS, CadenceStore
from app.notify.messages import advisory_message
from app.notify.service import Notifier, NotifyConfig
from app.notify.telegram import TelegramError
from app.storage.bars import SecondBarRepository

ASSET = 1861
T0 = 1_797_609_000


class FakeSender:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[str] = []
        self.fail = fail

    def send(self, text: str) -> int:
        if self.fail:
            raise TelegramError("simulated failure")
        self.sent.append(text)
        return len(self.sent)


def make_db(tmp_path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(tmp_path / "c.db"), isolation_level=None)
    SecondBarRepository(conn)
    return conn


def strategy(status="AVAILABLE", direction=None, group="g"):
    return {"status": status, "direction": direction, "group": group}


def payload(*, live=True, buy=0, sell=0, available=5, total_groups=5, gates_failing=(),
            strategies=None, minute_end=T0 + 600):
    all_gates = ["feed_live", "coverage", "consensus", "no_strong_veto", "combined_sample"]
    gates = [{"name": g, "passed": g not in gates_failing} for g in all_gates]
    failed = next((g["name"] for g in gates if not g["passed"]), None)
    direction = None
    if failed is None and buy != sell:
        direction = "BUY" if buy > sell else "SELL"
    return {
        "feed": {"state": "LIVE" if live else "STALE"},
        "consensus": {"buy": buy, "sell": sell, "neutral": total_groups - buy - sell,
                      "available": available, "total_groups": total_groups, "threshold": 4,
                      "groups": {}},
        "strategies": strategies if strategies is not None else [],
        "final_signal": {"direction": direction, "failed_gate": failed, "gates": gates,
                         "minute_end": minute_end},
        "shadow": {"per_expiry": {"3m": {"decided": 0}}},
    }


# -- selection -------------------------------------------------------------------

def test_validated_needs_every_gate_and_a_direction():
    assert advisory.validated_candidate(payload(buy=4, sell=0, gates_failing=("coverage",))) is None
    clean = payload(buy=4, sell=0, gates_failing=("combined_sample",))
    assert advisory.validated_candidate(clean) is None
    ok = payload(buy=4, sell=0, gates_failing=())
    ok["final_signal"]["failed_gate"] = None
    cand = advisory.validated_candidate(ok)
    assert cand is not None and cand.tier == advisory.VALIDATED and cand.direction == "BUY"
    assert cand.missing_gates == ()


def test_advisory_picks_more_agreeing_groups_then_fewer_opposing():
    a = payload(buy=3, sell=1, gates_failing=("coverage", "combined_sample"))
    b = payload(buy=2, sell=0, gates_failing=("coverage",))
    ranked = advisory.rank([advisory.advisory_candidate(a), advisory.advisory_candidate(b)])
    assert ranked[0].agreeing_groups == 3 and ranked[0].direction == "BUY"
    assert advisory.best_available([a]).missing_gates == ("coverage", "sample")


def test_tied_groups_fall_back_to_strategy_bias_and_are_tagged():
    strategies = [strategy(direction="SELL"), strategy(direction="SELL"),
                  strategy(direction="BUY")]
    tied = payload(buy=2, sell=2, gates_failing=("consensus",), strategies=strategies)
    cand = advisory.advisory_candidate(tied)
    assert cand.direction == "SELL" and cand.tie_break == "strategy_bias"
    assert cand.low_conviction is True


def test_a_level_vote_with_level_strategies_gives_no_candidate():
    level = payload(buy=2, sell=2, gates_failing=("consensus",),
                    strategies=[strategy(direction="BUY"), strategy(direction="SELL")])
    assert advisory.advisory_candidate(level) is None


def test_no_directional_evidence_gives_no_advisory():
    empty = payload(buy=0, sell=0, gates_failing=("coverage",),
                    strategies=[strategy(status="INSUFFICIENT_DATA")])
    assert advisory.advisory_candidate(empty) is None


def test_advisory_is_never_emitted_off_a_live_feed():
    assert advisory.advisory_candidate(payload(live=False, buy=3, sell=0)) is None


# -- cadence ---------------------------------------------------------------------

def test_advisory_waits_for_the_fourteen_minute_timer():
    p = payload(buy=2, sell=0, gates_failing=("coverage",))
    assert advisory.advisory_due(p, T0, T0 + CADENCE_SECONDS - 1) is None
    due = advisory.advisory_due(p, T0, T0 + CADENCE_SECONDS)
    assert due is not None and due.tier == advisory.ADVISORY
    assert advisory.advisory_due(p, None, T0 + 10_000) is None  # timer not started yet


def test_cadence_store_survives_a_restart(tmp_path):
    conn = make_db(tmp_path)
    CadenceStore(conn).mark(T0, "VALIDATED")
    assert CadenceStore(conn).last() == (T0, "VALIDATED")  # a new store reads the same row
    conn.close()


def test_cadence_block_reports_countdown_read_only(tmp_path):
    conn = make_db(tmp_path)
    assert advisory.cadence_block(conn, T0)["last_emitted_at"] is None
    CadenceStore(conn).mark(T0, "ADVISORY")
    block = advisory.cadence_block(conn, T0 + 300)
    assert block["seconds_until_due"] == CADENCE_SECONDS - 300
    assert block["last_tier"] == "ADVISORY"


# -- notifier: modes, tiers, isolation -------------------------------------------

def notifier(conn, sender, mode, clock):
    def snap(now):
        return current["payload"]
    current = {"payload": payload()}
    n = Notifier(conn, NotifyConfig(active_id=ASSET, expiry_seconds=180), sender, snap,
                 clock=lambda: clock["now"], mode=mode)
    return n, current


def test_guaranteed_mode_emits_an_advisory_on_the_fourteen_minute_timer(tmp_path):
    conn = make_db(tmp_path)
    sender = FakeSender()
    clock = {"now": T0}
    n, current = notifier(conn, sender, "guaranteed_15m", clock)
    current["payload"] = payload(buy=2, sell=0, gates_failing=("coverage", "combined_sample"))
    n.step()  # first LIVE observation starts the timer
    assert sender.sent == []
    clock["now"] = T0 + CADENCE_SECONDS - 1
    n.step()
    assert sender.sent == []
    clock["now"] = T0 + CADENCE_SECONDS
    n.step()
    assert len(sender.sent) == 1
    assert "[ADVISORY — Best Available | Unvalidated]" in sender.sent[0]
    assert "sample" in sender.sent[0]
    conn.close()


def test_no_evidence_warning_is_logged_once_per_due_window(tmp_path, caplog):
    conn = make_db(tmp_path)
    clock = {"now": T0}
    n, current = notifier(conn, FakeSender(), "guaranteed_15m", clock)
    current["payload"] = payload(buy=0, sell=0, gates_failing=("coverage",))
    n.step()  # starts the timer
    caplog.set_level("WARNING", logger="app.notify.service")
    clock["now"] = T0 + CADENCE_SECONDS
    for _ in range(5):  # the notifier polls every few seconds while the window stays due
        n.step()
    warnings = [r for r in caplog.records if "no directional evidence" in r.getMessage()]
    assert len(warnings) == 1
    conn.close()


def test_advisory_never_writes_the_strict_ledger(tmp_path):
    conn = make_db(tmp_path)
    clock = {"now": T0}
    n, current = notifier(conn, FakeSender(), "guaranteed_15m", clock)
    current["payload"] = payload(buy=2, sell=0, gates_failing=("coverage",))
    n.step()
    clock["now"] = T0 + CADENCE_SECONDS
    n.step()
    strict = conn.execute("SELECT COUNT(*) FROM shadow_trades").fetchone()[0]
    advisory_rows = conn.execute("SELECT COUNT(*) FROM shadow_advisory").fetchone()[0]
    assert strict == 0
    assert advisory_rows == len(shadow_store.EXPIRIES)  # one row per expiry, 3m/4m/5m
    conn.close()


def test_validated_signal_resets_the_timer(tmp_path):
    conn = make_db(tmp_path)
    clock = {"now": T0}
    n, current = notifier(conn, FakeSender(), "guaranteed_15m", clock)
    current["payload"] = payload(buy=2, sell=0, gates_failing=("coverage",))
    n.step()  # timer starts
    clock["now"] = T0 + 600
    current["payload"] = payload(buy=4, sell=0, gates_failing=())
    current["payload"]["final_signal"]["failed_gate"] = None
    n.step()  # VALIDATED posted; timer resets to now
    assert CadenceStore(conn).last()[1] == advisory.VALIDATED
    current["payload"] = payload(buy=2, sell=0, gates_failing=("coverage",))
    clock["now"] = T0 + 600 + CADENCE_SECONDS - 1
    n.step()
    assert conn.execute("SELECT COUNT(*) FROM shadow_advisory").fetchone()[0] == 0
    conn.close()


def test_off_mode_sends_nothing(tmp_path):
    conn = make_db(tmp_path)
    sender = FakeSender()
    clock = {"now": T0}
    n, current = notifier(conn, sender, "off", clock)
    current["payload"] = payload(buy=4, sell=0, gates_failing=())
    current["payload"]["final_signal"]["failed_gate"] = None
    n.step()
    clock["now"] = T0 + 10_000
    n.step()
    assert sender.sent == []
    conn.close()


def test_validated_only_mode_never_sends_an_advisory(tmp_path):
    conn = make_db(tmp_path)
    sender = FakeSender()
    clock = {"now": T0}
    n, current = notifier(conn, sender, "validated_only", clock)
    current["payload"] = payload(buy=2, sell=0, gates_failing=("coverage",))
    n.step()
    clock["now"] = T0 + 10_000
    n.step()
    assert sender.sent == []
    conn.close()


def test_failed_advisory_delivery_is_retried_not_marked_sent(tmp_path):
    conn = make_db(tmp_path)
    sender = FakeSender(fail=True)
    clock = {"now": T0}
    n, current = notifier(conn, sender, "guaranteed_15m", clock)
    current["payload"] = payload(buy=2, sell=0, gates_failing=("coverage",))
    n.step()
    clock["now"] = T0 + CADENCE_SECONDS
    n.step()
    assert conn.execute("SELECT COUNT(*) FROM shadow_advisory").fetchone()[0] == 0
    assert CadenceStore(conn).last()[1] == "START"  # the window was not marked as emitted
    conn.close()


# -- settlement and message wording -----------------------------------------------

def test_advisory_settles_at_each_expiry_in_its_own_ledger(tmp_path):
    conn = make_db(tmp_path)
    groups = '{"tier": "ADVISORY"}'
    shadow_store.record(conn, ASSET, "BUY", T0, groups, kind="advisory")
    assert conn.execute("SELECT COUNT(*) FROM shadow_advisory WHERE outcome IS NULL").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM shadow_trades").fetchone()[0] == 0
    conn.close()


def test_advisory_message_is_honest():
    text = advisory_message(
        instrument="EURUSD-op", direction="SELL", expiry_seconds=180, signal_second=T0,
        agreeing_groups=2, opposing_groups=0, total_groups=5, active_strategies=5,
        missing_gates=("coverage", "consensus"), tie_break=None, decided=0, required=200)
    assert text.startswith("SIGNAL  SELL  [ADVISORY — Best Available | Unvalidated]")
    assert "Missing gates" in text and "coverage, consensus" in text
    assert "Win rate: not validated (0/200 decided trades)." in text
    assert "high-probability" not in text.lower()
    assert "%" not in text  # no percentage, so no implied win rate


@pytest.mark.parametrize("mode", ["off", "validated_only", "guaranteed_15m"])
def test_every_mode_is_accepted(tmp_path, mode):
    conn = make_db(tmp_path)
    Notifier(conn, NotifyConfig(active_id=ASSET), None, lambda now: payload(), mode=mode)
    conn.close()


def test_unknown_mode_is_refused(tmp_path):
    conn = make_db(tmp_path)
    with pytest.raises(ValueError):
        Notifier(conn, NotifyConfig(active_id=ASSET), None, lambda now: payload(), mode="always")
    conn.close()
