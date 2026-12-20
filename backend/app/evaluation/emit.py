"""Emit the best-available signal, labelled honestly.

Rule: the family with the highest TRAINING win rate at the score expiry is emitted, provided it has
at least QUALITY.min_decided decided training trades, a training win rate above 0.5 (the owner's
rule), and a fire on some symbol. The signal is marked `passes_pass_mark: false` whenever the Holm
test does not admit it. The pass mark does not gate emission; the above-0.5 training rule does.
If no family qualifies, no signal is emitted (signal is null).

Honesty rules:
- The family is ranked on training trades only. Held-out numbers are reported next to it and are
  never used to choose it.
- The signal states its own held-out rate, interval and count, so the reader sees whether the
  training rate survives out of sample.
- Nothing is sent to any outward channel. The output is a file.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

from app.evaluation.defaults import QUALITY
from app.evaluation.minute_replay import MINUTE
from app.evaluation.outcomes import Outcome
from app.evaluation.selection import (
    BLOCKED_STRATEGIES,
    DEFAULT_STRATEGIES,
    PROPOSED_FAMILY_SUFFIXES,
    PROPOSED_STRATEGIES,
    SCORE_MINUTES,
    Hit,
    SymbolData,
    _label,
    is_proposed,
    run,
)
from app.evaluation.stats import wilson_interval

# A signal older than this is flagged stale; the goal's emit interval is 10-15 minutes.
MAX_SIGNAL_AGE_MINUTES = 15


def best_available(conn: sqlite3.Connection, instrument_ids: list[int],
                   now: int | None = None) -> dict[str, object] | None:
    """Best family by TRAINING win rate, with its latest decision candle across all symbols.

    A family qualifies for ranking if it has at least QUALITY.min_decided decided training trades
    and a training win rate above 0.5. The pass mark (Holm admission) is reported in
    `passes_pass_mark`; it does not gate emission.
    """
    res = run(conn, instrument_ids)
    stats: dict[str, tuple[int, int]] = res["train_stats"]  # type: ignore[assignment]
    candidates = {f: (w, d) for f, (w, d) in stats.items()
                  if d >= QUALITY.min_decided and w / d > 0.5}
    if not candidates:
        return None
    ranked = sorted(candidates.items(), key=lambda kv: (kv[1][0] / kv[1][1], kv[0]), reverse=True)
    datasets: list[SymbolData] = res["datasets"]  # type: ignore[assignment]
    # Walk families best-first and take the first one that has a fire on some symbol.
    chosen: tuple[str, int, int, Hit, SymbolData] | None = None
    for family, (tw, td) in ranked:
        latest: tuple[Hit, SymbolData] | None = None
        for d in datasets:
            for hit in d.hits:
                if hit.family != family:
                    continue
                if latest is None or hit.decision_open > latest[0].decision_open:
                    latest = (hit, d)
        if latest is not None:
            chosen = (family, tw, td, latest[0], latest[1])
            break
    if chosen is None:
        return None
    family, tw, td, hit, d = chosen
    lo, hi = wilson_interval(tw, td)
    held = res["per_family_test"][family][SCORE_MINUTES]  # type: ignore[index]
    adj: dict[str, float] = res["correction"]["holm_adjusted"]  # type: ignore[index]
    outcome = _label(d, hit)[SCORE_MINUTES]
    close_utc = hit.decision_open + MINUTE
    now_ts = int(datetime.now(UTC).timestamp()) if now is None else now
    return {
        "family": family,
        "direction": hit.direction,
        "instrument_id": d.instrument_id,
        "decision_candle_open_utc": datetime.fromtimestamp(hit.decision_open, tz=UTC).isoformat(),
        "decision_candle_age_minutes": round((now_ts - close_utc) / 60, 1),
        "stale": (now_ts - close_utc) / 60 > MAX_SIGNAL_AGE_MINUTES,
        "expiry_minutes": SCORE_MINUTES,
        "passes_pass_mark": family in res["admitted"],  # type: ignore[operator]
        "family_is_proposed": is_proposed(family),
        "training_rate_above_half": tw / td > 0.5,
        "training": {"decided": td, "wins": tw, "rate": round(tw / td, 4),
                     "wilson95": [round(lo, 4), round(hi, 4)]},
        "held_out": {"decided": held.decided, "wins": held.wins,
                     "rate": round(held.wins / held.decided, 4) if held.decided else None,
                     "wilson95": [round(x, 4) for x in held.interval()] if held.decided else None},
        "holm_adjusted_p": adj.get(family),
        "most_recent_fire_outcome": (outcome.value if outcome in (
            Outcome.WIN, Outcome.LOSS, Outcome.TIE) else "UNRESOLVED"),
        "ev_per_unit": None,
        "ev_note": "payout ratio not verified; expected value not computed",
        "combined_admitted_families": len(res["admitted"]),  # type: ignore[arg-type]
    }


def emit_once(db: str, out: Path) -> dict[str, object]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        ids = [int(r[0]) for r in conn.execute(
            "SELECT instrument_id FROM catalogue_detail ORDER BY instrument_id")]
        started = time.monotonic()
        signal = best_available(conn, ids)
        elapsed = round(time.monotonic() - started, 1)
    finally:
        conn.close()
    payload = {
        "generated_utc": datetime.now(UTC).isoformat(),
        "compute_seconds": elapsed,
        "strategies_evaluated": list(DEFAULT_STRATEGIES),
        "strategies_blocked": BLOCKED_STRATEGIES,
        "strategies_proposed": list(PROPOSED_STRATEGIES),
        "proposed_family_suffixes": list(PROPOSED_FAMILY_SUFFIXES),
        "signal": signal,
        "note": "Best-available signal. Not a qualifying signal unless passes_pass_mark is true.",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Emit the best-available signal to a file.")
    ap.add_argument("--db", default="data/iq_intelligence.db")
    ap.add_argument("--out", type=Path, default=Path("../docs/signals/latest-signal.json"))
    ap.add_argument("--every-seconds", type=int, default=0,
                    help="Re-emit on this interval (0 = run once).")
    ap.add_argument("--runs", type=int, default=1, help="With --every-seconds: number of runs.")
    args = ap.parse_args(argv)
    status = 0
    for i in range(args.runs):
        started = time.monotonic()
        payload = emit_once(args.db, args.out)
        print(json.dumps(payload, indent=2))
        signal = payload["signal"]
        if signal is None or signal["stale"]:
            status = 2  # no signal, or the decision candle is older than the interval
        if args.every_seconds and i + 1 < args.runs:
            time.sleep(max(0.0, args.every_seconds - (time.monotonic() - started)))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
