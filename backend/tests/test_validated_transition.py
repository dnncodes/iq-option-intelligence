"""Full validated transition: the final direction opens only when all five gates pass.

The strategies are patched to agree, so the only thing that changes between the two cases below
is the combined sample (`combined_sample`). That isolates the one gate that keeps a signal closed.
"""

from __future__ import annotations

import pytest

from app import dashboard as dash
from app.dashboard import build_dashboard

LIVE = {"state": "LIVE", "last_bar_at": None, "age_seconds": 4, "stale_after_seconds": 60,
        "clock_skew_seconds": None}
THRESHOLD = 4  # the default MIN_STRATEGY_CONVERGENCE


def _status(sid: str, direction: str) -> dict:
    return {"strategy_id": sid, "name": sid, "status": "AVAILABLE", "direction": direction,
            "reason": None, "fired": [], **dash._telemetry(sid, direction)}


@pytest.fixture
def agreeing(monkeypatch):
    """All seven strategies say BUY on a live feed. The sample is patched per test."""
    monkeypatch.setattr(dash, "feed_status", lambda *_a, **_k: LIVE)
    monkeypatch.setattr(dash, "strategy_1_status", lambda *_a, **_k: _status("strategy_1", "BUY"))
    monkeypatch.setattr(dash, "fibo_status", lambda _m, _d, _t: _status("strategy_2", "BUY"))
    monkeypatch.setattr(dash, "family_status",
                        lambda _c, _t, sid: _status(sid, "BUY"))
    return monkeypatch


def _sample(monkeypatch, value):
    monkeypatch.setattr(dash, "probability_block", lambda *_a, **_k: {
        "value": value,
        "statistic": "lower_95_bound" if value is not None else None,
        "reason": "validated" if value is not None else "not validated: 0 decided, 200 required",
        "strategy_1_decided": 200 if value is not None else 0,
    })


def _run(**kw):
    return build_dashboard(None, 1861, "M1", "3m", 0, THRESHOLD, **kw)


def test_all_five_gates_pass_and_the_direction_opens(agreeing):
    _sample(agreeing, 0.61)
    d = _run()
    fs = d["final_signal"]
    assert fs["direction"] == "BUY" and fs["state"] == "CONSENSUS"
    assert fs["failed_gate"] is None
    assert all(g["passed"] for g in fs["gates"]) and len(fs["gates"]) == 5


def test_without_the_sample_only_the_sample_gate_is_named(agreeing):
    _sample(agreeing, None)
    fs = _run()["final_signal"]
    assert fs["direction"] is None and fs["state"] == "NOT_VALIDATED"
    assert fs["failed_gate"] == "combined_sample"
    assert [g["name"] for g in fs["gates"] if not g["passed"]] == ["combined_sample"]


def test_one_dissenting_group_is_tolerated_once_validated(agreeing):
    _sample(agreeing, 0.61)
    agreeing.setattr(dash, "family_status", lambda _c, _t, sid: _status(
        sid, "SELL" if sid == "strategy_5" else "BUY"))
    fs = _run()["final_signal"]
    assert fs["direction"] == "BUY" and fs["failed_gate"] is None


def test_two_opposing_groups_keep_the_direction_closed_even_when_validated(agreeing):
    _sample(agreeing, 0.61)
    agreeing.setattr(dash, "family_status", lambda _c, _t, sid: _status(
        sid, "SELL" if sid in ("strategy_3", "strategy_5") else "BUY"))
    fs = _run()["final_signal"]
    assert fs["direction"] is None and fs["state"] == "NO_CONSENSUS"
    assert fs["failed_gate"] == "consensus"
