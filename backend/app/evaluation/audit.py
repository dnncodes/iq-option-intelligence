"""Audit every catalogue symbol against every strategy slot, from stored data only.

    python -m app.evaluation.audit --db data/iq_intelligence.db --out ../docs/audit

Writes two files:
- matrix-<date>.csv: one row per symbol with its scan status, history, and one cell per strategy.
- audit-<date>.md: counts by status, and the reason each strategy is blocked.

Cell rules (no value is invented; every status is derived from a stored fact):
- Scan: MOVING when the latest scan saw more than one distinct close, FROZEN when it saw frames
  with one close only (static last candle), SILENT when it saw no frames.
- Strategy 1 is RUN when the symbol has enough contiguous one-minute history to replay it; the
  replay's test-period counts are written. INSUFFICIENT when history exists but is too short,
  UNAVAILABLE when no history is stored.
- Strategies 2-7 are BLOCKED with the reason recorded in the strategy's report. No template is
  registered for them, so they cannot run on any symbol.
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app.evaluation.defaults import QUALITY
from app.evaluation.family_replay import MODULES, family_report
from app.evaluation.minute_replay import load_candles, prepare, split_summaries
from app.evaluation.replay import SOURCE_PARAMS
from app.strategies.strategy_1 import MIN_CANDLES

STRATEGY_IDS = tuple(f"strategy_{i}" for i in range(1, 8))

BLOCKED_REASON = {
    "strategy_2": "FIBO REI DAS BINARIAS is live on the dashboard; the emitter does not "
                  "evaluate it; families not registered",
}

FAMILY_STRATEGIES = ("strategy_3", "strategy_4", "strategy_5", "strategy_6", "strategy_7")


@dataclass
class SymbolRow:
    instrument_id: int
    name: str
    section: str
    suspended: bool
    scan: str
    frames: int
    candles: int
    strategy_1: str
    strategy_1_detail: str
    families: dict[str, tuple[str, str]] = field(default_factory=dict)


def scan_status(frames: int, distinct_closes: int) -> str:
    if frames == 0:
        return "SILENT"
    return "MOVING" if distinct_closes > 1 else "FROZEN"


def latest_scans(conn: sqlite3.Connection) -> dict[int, tuple[int, int]]:
    rows = conn.execute(
        """SELECT instrument_id, frames, distinct_closes FROM candle_scans
           WHERE scanned_at = (SELECT MAX(scanned_at) FROM candle_scans)"""
    ).fetchall()
    return {int(i): (int(f), int(d)) for i, f, d in rows}


def strategy_1_cell(conn: sqlite3.Connection, instrument_id: int) -> tuple[str, str, int]:
    candles = load_candles(conn, instrument_id)
    if not candles:
        return "UNAVAILABLE", "no stored one-minute candles", 0
    if len(candles) < MIN_CANDLES:
        return "INSUFFICIENT", f"{len(candles)} candles, need {MIN_CANDLES}", len(candles)
    split = split_summaries(prepare(candles), SOURCE_PARAMS)
    parts = []
    for minutes in sorted(split.test):
        s = split.test[minutes]
        if s.decided < QUALITY.min_decided:
            parts.append(f"{minutes}m test decided={s.decided} "
                         f"(below {QUALITY.min_decided}, no rate)")
            continue
        lo, hi = s.interval() or (0.0, 1.0)
        parts.append(f"{minutes}m test decided={s.decided} wins={s.wins} "
                     f"rate={s.wins / s.decided:.3f} CI=[{lo:.3f},{hi:.3f}]")
    return "RUN", "; ".join(parts), len(candles)


def family_cell(conn: sqlite3.Connection, instrument_id: int, strategy: str) -> tuple[str, str]:
    """Status and detail for one strategy's families on one symbol (test-period counts only)."""
    candles = load_candles(conn, instrument_id)
    if not candles:
        return "UNAVAILABLE", "no stored one-minute candles"
    module = MODULES[strategy]
    if len(candles) < module.MIN_BARS:
        return "INSUFFICIENT", f"{len(candles)} candles, need {module.MIN_BARS}"
    reports = family_report(candles, strategy)
    parts = []
    score = QUALITY.score_expiry_seconds // 60
    for family in module.FAMILIES:
        r = reports[family]
        if family_is_event_only(strategy, family):
            parts.append(f"{family}: events={r.fired} (no direction, not labelled)")
            continue
        s3 = r.summaries[score]
        if s3.decided < QUALITY.min_decided:
            parts.append(f"{family}: signals={r.signals} test decided={s3.decided} "
                         f"(below {QUALITY.min_decided}, no rate)")
            continue
        lo, hi = s3.interval() or (0.0, 1.0)
        parts.append(f"{family}: signals={r.signals} {score}m test decided={s3.decided} "
                     f"wins={s3.wins} rate={s3.wins / s3.decided:.3f} CI=[{lo:.3f},{hi:.3f}]")
    return "RUN", "; ".join(parts)


def family_is_event_only(strategy: str, family: str) -> bool:
    return family in getattr(MODULES[strategy], "EVENT_FAMILIES", ())


def build_rows(conn: sqlite3.Connection) -> list[SymbolRow]:
    scans = latest_scans(conn)
    rows: list[SymbolRow] = []
    for iid, name, section, suspended in conn.execute(
        """SELECT instrument_id, catalogue_name, section, is_suspended
           FROM catalogue_detail ORDER BY instrument_id"""
    ):
        frames, distinct = scans.get(int(iid), (0, 0))
        status, detail, count = strategy_1_cell(conn, int(iid))
        families = {st: family_cell(conn, int(iid), st) for st in FAMILY_STRATEGIES}
        rows.append(SymbolRow(int(iid), str(name), str(section), bool(suspended),
                              scan_status(frames, distinct), frames, count, status, detail,
                              families))
    return rows


def write_matrix(rows: list[SymbolRow], path: Path) -> None:
    header = ["instrument_id", "catalogue_name", "section", "suspended", "scan", "frames",
              "candles", "strategy_1", "strategy_1_detail",
              "strategy_2", *FAMILY_STRATEGIES, *[f"{s}_detail" for s in FAMILY_STRATEGIES]]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for r in rows:
            writer.writerow([r.instrument_id, r.name, r.section, int(r.suspended), r.scan,
                             r.frames, r.candles, r.strategy_1, r.strategy_1_detail,
                             "BLOCKED",
                             *[r.families[st][0] for st in FAMILY_STRATEGIES],
                             *[r.families[st][1] for st in FAMILY_STRATEGIES]])


def write_summary(rows: list[SymbolRow], path: Path, run_date: date) -> None:
    def count(pred) -> int:  # noqa: ANN001
        return sum(1 for r in rows if pred(r))

    lines = [
        f"# Audit {run_date.isoformat()}",
        "",
        f"Symbols audited: {len(rows)} (catalogue, latest scan and stored history).",
        "",
        "## Scan status",
        "",
        "| Status | Count |",
        "|---|---|",
        f"| MOVING | {count(lambda r: r.scan == 'MOVING')} |",
        f"| FROZEN | {count(lambda r: r.scan == 'FROZEN')} |",
        f"| SILENT | {count(lambda r: r.scan == 'SILENT')} |",
        "",
        "## Strategy 1 (RUN / INSUFFICIENT / UNAVAILABLE)",
        "",
        "| Status | Count |",
        "|---|---|",
        f"| RUN | {count(lambda r: r.strategy_1 == 'RUN')} |",
        f"| INSUFFICIENT | {count(lambda r: r.strategy_1 == 'INSUFFICIENT')} |",
        f"| UNAVAILABLE | {count(lambda r: r.strategy_1 == 'UNAVAILABLE')} |",
        "",
        "## Strategies 3-7 (families, test period)",
        "",
    ]
    for st in FAMILY_STRATEGIES:
        counts = {k: sum(1 for r in rows if r.families[st][0] == k)
                  for k in ("RUN", "INSUFFICIENT", "UNAVAILABLE")}
        lines.append(f"- **{st}**: RUN {counts['RUN']}, INSUFFICIENT {counts['INSUFFICIENT']}, "
                     f"UNAVAILABLE {counts['UNAVAILABLE']}")
    lines += [
        "",
        "## Strategy 2",
        "",
        f"BLOCKED for all symbols: {BLOCKED_REASON['strategy_2']}.",
    ]
    lines += [
        "",
        "## Not verified",
        "",
        "- OTC classification: the catalogue name is a hint only. No symbol is classified OTC or "
        "SPOT by evidence.",
        "- Broker payout and expiry rules: not verified, so no breakeven is quoted.",
        "- Retention beyond 7 days of history: not verified.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit symbols against strategy slots.")
    parser.add_argument("--db", default="data/iq_intelligence.db")
    parser.add_argument("--out", type=Path, default=Path("../docs/audit"))
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        rows = build_rows(conn)
    finally:
        conn.close()
    stamp = args.date.isoformat()
    write_matrix(rows, args.out / f"matrix-{stamp}.csv")
    write_summary(rows, args.out / f"audit-{stamp}.md", args.date)
    print({"symbols": len(rows)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
