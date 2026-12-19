"""Emit the best-available signal, labelled honestly.

Rule (decided by the owner for this run): if no family passes the admission test, the family with
the highest TRAINING win rate at the score expiry is emitted, provided it has at least
QUALITY.min_decided decided trades and a training rate above 0.5. The signal is marked
`passes_pass_mark: false` whenever the Holm test does not admit it.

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
from datetime import UTC, datetime
from pathlib import Path

from app.evaluation.defaults import QUALITY
from app.evaluation.outcomes import Outcome
from app.evaluation.selection import (
    DEFAULT_STRATEGIES,
    SCORE_MINUTES,
    _label,
    _symbol_data,
    run,
)
from app.evaluation.stats import wilson_interval


def best_available(conn: sqlite3.Connection, instrument_ids: list[int]) -> dict[str, object] | None:
    res = run(conn, instrument_ids)
    stats: dict[str, tuple[int, int]] = res["train_stats"]  # type: ignore[assignment]
    candidates = {f: (w, d) for f, (w, d) in stats.items() if d >= QUALITY.min_decided}
    ranked = sorted(candidates.items(), key=lambda kv: kv[1][0] / kv[1][1],
                    reverse=True)
    ranked = [(f, wd) for f, wd in ranked if wd[0] / wd[1] > 0.5]
    if not ranked:
        return None
    family, (tw, td) = ranked[0]
    lo, hi = wilson_interval(tw, td)
    held = res["per_family_test"][family][SCORE_MINUTES]  # type: ignore[index]
    adj: dict[str, float] = res["correction"]["holm_adjusted"]  # type: ignore[index]
    # Find the most recent decision candle at which this family fired, across all symbols.
    latest = None
    for iid in instrument_ids:
        d = _symbol_data(conn, iid, DEFAULT_STRATEGIES)
        if d is None:
            continue
        for hit in d.hits:
            if hit.family != family:
                continue
            if latest is None or hit.decision_open > latest[0].decision_open:
                latest = (hit, iid, d)
    if latest is None:
        return None
    hit, iid, d = latest
    outcome = _label(d, hit)[SCORE_MINUTES]
    return {
        "family": family,
        "direction": hit.direction,
        "instrument_id": iid,
        "decision_candle_open_utc": datetime.fromtimestamp(hit.decision_open, tz=UTC).isoformat(),
        "expiry_minutes": SCORE_MINUTES,
        "passes_pass_mark": family in res["admitted"],  # type: ignore[operator]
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Emit the best-available signal to a file.")
    ap.add_argument("--db", default="data/iq_intelligence.db")
    ap.add_argument("--out", type=Path, default=Path("../docs/signals/latest-signal.json"))
    args = ap.parse_args(argv)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        ids = [int(r[0]) for r in conn.execute(
            "SELECT instrument_id FROM catalogue_detail ORDER BY instrument_id")]
        signal = best_available(conn, ids)
    finally:
        conn.close()
    payload = {
        "generated_utc": datetime.now(UTC).isoformat(),
        "signal": signal,
        "note": "Best-available signal. Not a qualifying signal unless passes_pass_mark is true.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
