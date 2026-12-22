"""Validation gates: each one is named, the first failing one is reported, and no final direction
is shown unless every gate passes."""

from __future__ import annotations

from app.dashboard import consensus, validation_gates


def _vote(group: str, direction: str) -> dict:
    return {"status": "AVAILABLE", "group": group, "direction": direction}


SIX_GROUPS_FOUR_BUY = [_vote("a", "BUY"), _vote("b", "BUY"), _vote("c", "BUY"),
                       _vote("d", "BUY"), _vote("e", "NEUTRAL"), _vote("f", "SELL")]
VETO = [_vote("a", "BUY"), _vote("b", "BUY"), _vote("c", "BUY"),
        _vote("d", "SELL"), _vote("e", "SELL"), _vote("f", "NEUTRAL")]


def _failing(votes, feed_state="LIVE", probability_value=None) -> list[str]:
    agreement = consensus(votes, 3)
    probability = {"value": probability_value, "reason": "not validated: no sample"}
    gates = validation_gates({"state": feed_state}, agreement, probability, 3)
    return [g["name"] for g in gates if not g["passed"]]


def test_every_gate_passes_only_when_the_sample_is_validated():
    assert _failing(SIX_GROUPS_FOUR_BUY, probability_value=0.6) == []


def test_the_first_failing_gate_is_named_not_a_generic_label():
    assert _failing(SIX_GROUPS_FOUR_BUY, feed_state="NO_DATA")[0] == "feed_live"


def test_without_a_validated_sample_the_sample_gate_is_the_one_named():
    assert _failing(SIX_GROUPS_FOUR_BUY) == ["combined_sample"]


def test_an_opposing_veto_blocks_the_direction_and_names_the_gate():
    assert _failing(VETO, probability_value=0.6) == ["consensus", "no_strong_veto"]
