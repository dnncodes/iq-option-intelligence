"""Replay the strategy families over the stored one-minute candles of one symbol.

For each family, signals are produced bar by bar on closed candles, labelled at 2, 3 and 5
minutes with the same rule as the Strategy 1 replay (minute_replay.label_minutes), and
summarised on the TEST period only, using the shared QUALITY defaults.

Contiguity: the candles are split into runs wherever the one-minute sequence has a gap (for
example the weekend). Each run is evaluated on its own, so no indicator or filter crosses a gap.
Event-only families (strategy 5 setups) are counted but never labelled, because they have no
direction.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from types import ModuleType

from app.contracts.models import Candle, Direction
from app.evaluation.defaults import QUALITY
from app.evaluation.minute_replay import MINUTE, label_minutes
from app.evaluation.outcomes import Labelled, Signal
from app.evaluation.stats import Summary, summarise
from app.strategies import (
    strategy_2_proposed,
    strategy_3,
    strategy_4,
    strategy_5,
    strategy_6,
    strategy_7,
)
from app.strategies.families import OHLC

MODULES: dict[str, ModuleType] = {
    "strategy_2_proposed": strategy_2_proposed,
    "strategy_3": strategy_3,
    "strategy_4": strategy_4,
    "strategy_5": strategy_5,
    "strategy_6": strategy_6,
    "strategy_7": strategy_7,
}


@dataclass
class FamilyReport:
    strategy: str
    family: str
    fired: int = 0  # every bar where the family fired, including event-only families
    labelled: list[tuple[int, Labelled]] = field(default_factory=list)  # (decision open, label)
    signals: int = 0  # directional signals (labelled)
    summaries: dict[int, Summary] = field(default_factory=dict)  # minutes -> test summary
    test_decided: int = 0


def contiguous_runs(candles: Sequence[Candle]) -> list[list[Candle]]:
    runs: list[list[Candle]] = []
    for c in sorted(candles, key=lambda x: x.open_time):
        t = int(c.open_time.timestamp())
        if runs and t - int(runs[-1][-1].open_time.timestamp()) == MINUTE:
            runs[-1].append(c)
        else:
            runs.append([c])
    return runs


def _bars(run: Sequence[Candle]) -> tuple[list[OHLC], list[int]]:
    bars = [OHLC(open=c.open, high=c.high, low=c.low, close=c.close) for c in run]
    times = [int(c.open_time.timestamp()) for c in run]
    return bars, times


def family_report(candles: Sequence[Candle], strategy: str) -> dict[str, FamilyReport]:
    module = MODULES[strategy]
    runs = contiguous_runs(candles)
    opens = {int(c.open_time.timestamp()): c.open for c in candles}
    closes = {int(c.open_time.timestamp()): c.close for c in candles}
    reports = {f: FamilyReport(strategy, f) for f in module.FAMILIES}
    if not runs:
        return reports

    first = int(min(c.open_time for c in candles).timestamp())
    last = int(max(c.open_time for c in candles).timestamp())
    cutoff = first + int((last - first) * QUALITY.train_fraction)
    embargo_start = cutoff + QUALITY.embargo_seconds

    for run in runs:
        bars, times = _bars(run)
        if len(bars) < module.MIN_BARS:
            continue
        per_family = module.evaluate(bars, times)
        for family, hits in per_family.items():
            report = reports[family]
            for index, direction in hits:
                report.fired += 1
                if direction is Direction.NEUTRAL:
                    continue  # event only: counted, never labelled
                decision_open = times[index]
                report.signals += 1
                signal = Signal(decision_open + MINUTE - 1, direction.value)
                for minutes in QUALITY.expiries_seconds:
                    lab = label_minutes(signal, decision_open, opens, closes, minutes // MINUTE)
                    report.labelled.append((decision_open, lab))

    score_minutes = QUALITY.score_expiry_seconds // MINUTE
    for report in reports.values():
        test_items = [(t, lab) for t, lab in report.labelled if t >= embargo_start]
        for expiry_s in QUALITY.expiries_seconds:
            report.summaries[expiry_s // MINUTE] = summarise(
                [lab for _, lab in test_items], expiry_s
            )
        report.test_decided = report.summaries[score_minutes].decided
    return reports
