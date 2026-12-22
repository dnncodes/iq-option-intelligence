"""Read-only view of the emitter's output file (docs/signals/latest-signal.json).

The emitter (app.evaluation.emit) is the only producer of this file. This module never writes
it and never recomputes a statistic: every number is passed through from the file. What it adds
is derived from the file's own facts, so the browser never has to interpret raw emitter fields:

- the status of each of the seven strategy slots (in the emitter, blocked, proposed only),
- the age of the decision candle at the time of the request, and whether it is stale,
- the reasons the candidate is not a signal to act on, as a list of plain sentences.

A missing or unreadable file is reported as `available: false` with a reason, never as an empty
signal, so the page cannot mistake "nothing was emitted" for "the file could not be read".
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.dashboard import STRATEGY_IDS, STRATEGY_NAMES

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = REPO_ROOT / "docs" / "signals" / "latest-signal.json"

# A decision candle older than this is not current. Mirrors the emitter's own staleness limit
# (evaluation.emit.MAX_SIGNAL_AGE_MINUTES) so the page and the file never disagree.
STALE_AFTER_MINUTES = 15.0

LIVE_STRATEGY_2 = "strategy_2"
SLOT_IN_EMITTER = "IN_EMITTER"
SLOT_PROPOSED_ONLY = "PROPOSED_ONLY"
SLOT_BLOCKED = "BLOCKED"
SLOT_NOT_EVALUATED = "NOT_EVALUATED"


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def slot_states(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """One entry per strategy slot, derived only from the lists the emitter wrote."""
    evaluated = set(payload.get("strategies_evaluated") or [])
    blocked = payload.get("strategies_blocked") or {}
    slots = []
    for sid in STRATEGY_IDS:
        reason = None
        if sid == LIVE_STRATEGY_2 and sid in blocked:
            # Strategy 2 is FIBO REI DAS BINARIAS on the dashboard. The emitter's legacy EMA
            # variant may still be evaluated for history, but it is not the live slot.
            state, reason = SLOT_BLOCKED, blocked[sid]
        elif f"{sid}_proposed" in evaluated and sid in blocked:
            state, reason = SLOT_PROPOSED_ONLY, blocked[sid]
        elif sid in blocked:
            state, reason = SLOT_BLOCKED, blocked[sid]
        elif sid in evaluated:
            state = SLOT_IN_EMITTER
        else:
            state = SLOT_NOT_EVALUATED
        slots.append({"strategy_id": sid, "name": STRATEGY_NAMES[sid], "state": state,
                      "reason": reason})
    return slots


def _rate(block: object) -> dict[str, Any] | None:
    """Pass a {decided, wins, rate, wilson95} block through, or None if it is malformed."""
    if not isinstance(block, dict):
        return None
    interval = block.get("wilson95")
    decided, wins, rate = block.get("decided"), block.get("wins"), block.get("rate")
    if not (isinstance(decided, int) and isinstance(wins, int) and isinstance(rate, int | float)):
        return None
    if not (isinstance(interval, list) and len(interval) == 2):
        return None
    return {"decided": decided, "wins": wins, "rate": float(rate),
            "interval": [float(interval[0]), float(interval[1])]}


def reasons_not_actionable(signal: dict[str, Any], age_minutes: float | None,
                           stale: bool) -> list[str]:
    """Why a candidate is not a signal to act on, from the signal's own facts only."""
    reasons: list[str] = []
    held = signal.get("held_out")
    if held is not None and held["rate"] <= 0.5:
        reasons.append(f"Held-out rate is {held['rate'] * 100:.1f}%, not above 50%.")
    if not signal.get("passes_pass_mark"):
        reasons.append("Multiple-testing pass mark (Holm) is not met.")
    if stale:
        age = "unknown" if age_minutes is None else f"{age_minutes:.0f} min"
        reasons.append(f"Decision candle is {age} old (limit {STALE_AFTER_MINUTES:.0f} min).")
    if signal.get("ev_per_unit") is None:
        reasons.append("Payout is unverified, so expected value is not computed.")
    if signal.get("family_is_proposed"):
        reasons.append("The family is the legacy EMA variant, not the live strategy.")
    return reasons


def read_emitted(path: Path, now: datetime,
                 symbols: dict[int, str] | None = None) -> dict[str, Any]:
    """The emitter's latest output, labelled. Never raises on a missing or damaged file."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"available": False, "reason": "no emitter output yet; run app.evaluation.emit"}
    except (OSError, json.JSONDecodeError) as exc:
        return {"available": False, "reason": f"emitter output unreadable ({type(exc).__name__})"}
    if not isinstance(raw, dict):
        return {"available": False, "reason": "emitter output has an unexpected shape"}

    generated = _parse_utc(raw.get("generated_utc"))
    out: dict[str, Any] = {
        "available": True,
        "generated_at": generated.isoformat() if generated else None,
        "file_age_minutes": (round((now - generated).total_seconds() / 60, 1)
                             if generated else None),
        "slots": slot_states(raw),
        "signal": None,
        "combined_admitted_families": None,
        "note": raw.get("note") if isinstance(raw.get("note"), str) else None,
    }
    sig = raw.get("signal")
    if not isinstance(sig, dict):
        return out

    candle = _parse_utc(sig.get("decision_candle_open_utc"))
    expiry = sig.get("expiry_minutes")
    # The candle closes one minute after it opens; age is measured from the close, as the
    # emitter does.
    age = (round((now - candle).total_seconds() / 60 - 1, 1) if candle else None)
    stale = age is None or age > STALE_AFTER_MINUTES
    instrument_id = sig.get("instrument_id")
    parsed = {
        "family": sig.get("family"),
        "direction": sig.get("direction") if sig.get("direction") in ("BUY", "SELL") else None,
        "instrument_id": instrument_id if isinstance(instrument_id, int) else None,
        "symbol": (symbols or {}).get(instrument_id) if isinstance(instrument_id, int) else None,
        "decision_candle_open": candle.isoformat() if candle else None,
        "decision_candle_age_minutes": age,
        "stale": stale,
        "expiry_minutes": expiry if isinstance(expiry, int) else None,
        "passes_pass_mark": bool(sig.get("passes_pass_mark")),
        "holm_adjusted_p": sig.get("holm_adjusted_p"),
        "training": _rate(sig.get("training")),
        "held_out": _rate(sig.get("held_out")),
        "ev_per_unit": sig.get("ev_per_unit"),
        "ev_note": sig.get("ev_note"),
        "family_is_proposed": bool(sig.get("family_is_proposed")),
    }
    parsed["reasons"] = reasons_not_actionable(parsed, age, stale)
    # A candidate is actionable only if nothing above blocks it. Today nothing can make it so
    # without a verified payout, which keeps the flag conservative by construction.
    parsed["actionable"] = not parsed["reasons"]
    out["signal"] = parsed
    out["combined_admitted_families"] = sig.get("combined_admitted_families")
    return out
