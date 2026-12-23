"""Message text. Pure functions: no I/O, so every wording rule is testable.

Every message follows the same layout and the same honesty rules:
- It says it is a signal, not a guarantee.
- It never states a win rate. A win rate is shown only once the history is validated,
  and no such message exists in this module yet.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.evaluation.outcomes import Outcome

RULE = "-" * 34
NOT_A_GUARANTEE = "Signals are not guarantees. Trade only what you can afford to lose."


def _utc(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _minutes(expiry_seconds: int) -> str:
    minutes = expiry_seconds // 60
    return f"{minutes} minute" + ("" if minutes == 1 else "s")


def _fields(rows: list[tuple[str, str]]) -> list[str]:
    width = max(len(label) for label, _ in rows)
    return [f"{label:<{width}}  {value}" for label, value in rows]


VALIDATED_TAG = "[VALIDATED]"
ADVISORY_TAG = "[ADVISORY \u2014 Best Available | Unvalidated]"


def signal_message(*, instrument: str, strategy_name: str, direction: str,
                   expiry_seconds: int, signal_second: int, groups: str = "",
                   breakdown: tuple[str, ...] = ()) -> str:
    detail = []
    if groups:
        detail = [f"Groups     {groups}", *(f"  {line}" for line in breakdown), RULE]
    return "\n".join([
        f"SIGNAL  {direction}  {VALIDATED_TAG}",
        RULE,
        *_fields([
            ("Instrument", instrument),
            ("Strategy", strategy_name),
            ("Expiry", f"{_minutes(expiry_seconds)}, from the next one-second bar"),
            ("Signal bar", _utc(signal_second)),
        ]),
        RULE,
        *detail,
        "Win rate: not validated yet. Results follow after each expiry.",
        "This is a signal, not a guarantee.",
    ])


def result_message(*, instrument: str, strategy_name: str, direction: str,
                   expiry_seconds: int, signal_second: int, outcome: Outcome,
                   entry_price: float | None, exit_price: float | None) -> str:
    if outcome is Outcome.UNRESOLVED:
        header = "RESULT  NO RESULT"
        note = "Complete price data was missing for this expiry, so no result is shown."
        prices: list[tuple[str, str]] = []
    else:
        header = f"RESULT  {outcome.value}"
        note = ""
        prices = []
        if entry_price is not None and exit_price is not None:
            prices = [("Entry", f"{entry_price:.6f}"), ("Exit", f"{exit_price:.6f}")]
    lines = [
        header,
        RULE,
        *_fields([
            ("Instrument", instrument),
            ("Strategy", strategy_name),
            ("Signal", f"{direction} at {_utc(signal_second)}, {_minutes(expiry_seconds)}"),
            *prices,
        ]),
    ]
    if note:
        lines += [RULE, note]
    lines += [RULE, NOT_A_GUARANTEE]
    return "\n".join(lines)


def advisory_message(*, instrument: str, direction: str, expiry_seconds: int,
                     signal_second: int, agreeing_groups: int, opposing_groups: int,
                     total_groups: int, active_strategies: int, missing_gates: tuple[str, ...],
                     tie_break: str | None, decided: int, required: int) -> str:
    """Tier 2. Never says high-probability: the accuracy of an advisory is not known yet."""
    missing = ", ".join(missing_gates) if missing_gates else "none"
    vote = ("level vote, broken by strategy bias" if tie_break
            else f"{agreeing_groups} agree, {opposing_groups} oppose")
    return "\n".join([
        f"SIGNAL  {direction}  {ADVISORY_TAG}",
        RULE,
        *_fields([
            ("Instrument", instrument),
            ("Strategy", "Best available across correlation groups"),
            ("Expiry", f"{_minutes(expiry_seconds)}, from the next one-second bar"),
            ("Signal bar", _utc(signal_second)),
        ]),
        RULE,
        *_fields([
            ("Groups", f"{vote} (of {total_groups}); {active_strategies} strategies active"),
            ("Missing gates", missing),
            ("Low conviction", "yes"),
        ]),
        RULE,
        f"Win rate: not validated ({decided}/{required} decided trades).",
        "This is the closest candidate, not a validated signal. Accuracy is unknown.",
        "Not a guarantee. Trade only what you can afford to lose.",
    ])
