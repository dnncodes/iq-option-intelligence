"""Select which strategy families contribute to one combined signal, using training data only.

Pipeline (closed candles only; no live forming-candle evaluation):
1. Every directional family of strategies 3-7 is run over the stored one-minute candles of every
   symbol. Event-only families (strategy 5 setups, no direction) are excluded.
2. Each symbol's timeline is split by time, using the same train fraction and embargo as the
   replay (QUALITY). Training trades choose the families; test trades score the result.
3. Admission is a hypothesis test on TRAINING trades at the score expiry, one test per family:
   H1 is "win rate above 0.5", tested one-sided (app.evaluation.multiplicity). Only families with
   at least QUALITY.min_decided decided trades are tested. Holm step-down controls the
   family-wise error rate at ALPHA across all tested families, so testing many families does not
   inflate the chance of admitting a false one. An admitted family also needs a training rate above
   0.5. Its weight is the Wilson 95% lower bound minus 0.5.
4. Combined signal, per decision candle: the admitted families that fire on that candle vote with
   their weights. If admitted families disagree (both BUY and SELL fire), no signal is emitted.
5. The combined signal is scored on TEST trades only, at every QUALITY expiry, with the same
   floor and the same Wilson interval as every other result.

No win rate, payout or accuracy is assumed anywhere. Labels come from the same rule as the replay.
Multiplicity: Holm correction across every tested family at ALPHA. Test-period results are
reported with Benjamini-Hochberg q-values for transparency; the admission decision is made on
training data only.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from types import ModuleType

from app.evaluation.defaults import QUALITY
from app.evaluation.family_replay import MODULES, _bars, contiguous_runs
from app.evaluation.minute_replay import MINUTE, label_minutes, load_candles
from app.evaluation.multiplicity import (
    benjamini_hochberg,
    holm,
    holm_adjusted,
    one_sided_binomial_p,
)
from app.evaluation.outcomes import Labelled as Result
from app.evaluation.outcomes import Outcome, Signal
from app.evaluation.replay import SOURCE_PARAMS, strategy_1_signals
from app.evaluation.stats import Summary, summarise, wilson_interval

ALPHA = 0.05  # family-wise error rate for admission
FDR_Q = 0.05  # false discovery rate reported on the held-out half

SCORE_MINUTES = QUALITY.score_expiry_seconds // 60
EXPIRY_MINUTES = tuple(s // 60 for s in QUALITY.expiries_seconds)


@dataclass(frozen=True)
class Hit:
    family: str  # "strategy_N.family"
    decision_open: int
    direction: str  # "BUY" or "SELL"


@dataclass
class Labelled:
    family: str
    decision_open: int
    direction: str
    outcomes: dict[int, Outcome]  # expiry minutes -> outcome


@dataclass
class SymbolData:
    instrument_id: int
    opens: dict[int, float]
    closes: dict[int, float]
    cutoff: int
    embargo_start: int
    hits: list[Hit] = field(default_factory=list)
    labels: dict[Hit, dict[int, Outcome]] = field(default_factory=dict)  # memo, see _label


def shared_window(conn: sqlite3.Connection, instrument_ids: list[int]) -> tuple[int, int] | None:
    """Earliest and latest stored minute across ALL the given symbols (epoch seconds).

    One calendar window for every symbol: a per-symbol window would let one symbol's test period
    overlap another symbol's training period in calendar time, which leaks information.
    """
    if not instrument_ids:
        return None
    marks = ",".join("?" * len(instrument_ids))
    # Only "?" placeholders are interpolated; every value is bound as a parameter.
    query = f"SELECT MIN(from_ts), MAX(from_ts) FROM candles_history WHERE size = ? AND instrument_id IN ({marks})"  # noqa: S608, E501
    lo, hi = conn.execute(
        query,
        (MINUTE, *instrument_ids),
    ).fetchone()
    if lo is None:
        return None
    return int(lo), int(hi)


def _symbol_data(conn: sqlite3.Connection, instrument_id: int,
                 strategies: tuple[str, ...], window: tuple[int, int]) -> SymbolData | None:
    candles = load_candles(conn, instrument_id)
    if not candles:
        return None
    opens = {int(c.open_time.timestamp()): c.open for c in candles}
    closes = {int(c.open_time.timestamp()): c.close for c in candles}
    first, last = window
    cutoff = first + int((last - first) * QUALITY.train_fraction)
    data = SymbolData(instrument_id, opens, closes, cutoff, cutoff + QUALITY.embargo_seconds)
    for strategy in strategies:
        if strategy == STRATEGY_1:
            for run in contiguous_runs(candles):
                for sig in strategy_1_signals(run, SOURCE_PARAMS):
                    decision_open = sig.second - (MINUTE - 1)
                    data.hits.append(Hit(f"{strategy}.signal", decision_open, sig.direction))
            continue
        module: ModuleType = MODULES[strategy]
        # Event-only families have no direction; non-source families are not from the source.
        excluded = set(getattr(module, "EVENT_FAMILIES", ()))
        for run in contiguous_runs(candles):
            bars, times = _bars(run)
            if len(bars) < module.MIN_BARS:
                continue
            for family, hits in module.evaluate(bars, times).items():
                if family in excluded:
                    continue
                for index, direction in hits:
                    if direction.value in ("BUY", "SELL"):
                        data.hits.append(Hit(f"{strategy}.{family}", times[index], direction.value))
    return data


def _label(data: SymbolData, hit: Hit) -> dict[int, Outcome]:
    """Outcome of one hit at every expiry. Memoised: the same hit is labelled once per run."""
    cached = data.labels.get(hit)
    if cached is not None:
        return cached
    out: dict[int, Outcome] = {}
    for m in EXPIRY_MINUTES:
        sig = Signal(hit.decision_open + MINUTE - 1, hit.direction)
        out[m] = label_minutes(sig, hit.decision_open, data.opens, data.closes, m).outcome
    data.labels[hit] = out
    return out


def _tally(outcomes: list[Outcome]) -> tuple[int, int]:
    wins = sum(o is Outcome.WIN for o in outcomes)
    decided = sum(o in (Outcome.WIN, Outcome.LOSS) for o in outcomes)
    return wins, decided


def train_stats(datasets: list[SymbolData]) -> dict[str, tuple[int, int]]:
    """(wins, decided) per family on TRAINING trades at the score expiry."""
    acc: dict[str, list[Outcome]] = defaultdict(list)
    for d in datasets:
        for hit in d.hits:
            if hit.decision_open < d.cutoff:
                acc[hit.family].append(_label(d, hit)[SCORE_MINUTES])
    return {f: _tally(v) for f, v in acc.items()}


@dataclass(frozen=True)
class Admitted:
    family: str
    wins: int
    decided: int
    rate: float
    lower: float
    p_value: float
    holm_adjusted: float
    weight: float


def select(stats: dict[str, tuple[int, int]], alpha: float = ALPHA) -> dict[str, Admitted]:
    """Admit families whose training win rate is above 0.5 after Holm correction at `alpha`."""
    tested = {f: (w, d) for f, (w, d) in stats.items() if d >= QUALITY.min_decided}
    p_values = {f: one_sided_binomial_p(w, d) for f, (w, d) in tested.items()}
    rejected = holm(p_values, alpha) if p_values else {}
    adjusted = holm_adjusted(p_values) if p_values else {}
    out: dict[str, Admitted] = {}
    for family in sorted(tested):
        wins, decided = tested[family]
        rate = wins / decided
        if not rejected[family] or rate <= 0.5:
            continue
        lower, _ = wilson_interval(wins, decided)
        out[family] = Admitted(family, wins, decided, rate, lower, p_values[family],
                               adjusted[family], lower - 0.5)
    return out


def correction_report(stats: dict[str, tuple[int, int]], alpha: float = ALPHA) -> dict[str, object]:
    """Every tested family with its raw and Holm-adjusted p-value, for the report."""
    tested = {f: (w, d) for f, (w, d) in stats.items() if d >= QUALITY.min_decided}
    p_values = {f: one_sided_binomial_p(w, d) for f, (w, d) in tested.items()}
    return {
        "m": len(p_values),
        "alpha": alpha,
        "p_values": p_values,
        "holm_adjusted": holm_adjusted(p_values) if p_values else {},
        "rejected": holm(p_values, alpha) if p_values else {},
    }


def held_out_fdr(datasets: list[SymbolData], admitted: dict[str, Admitted]) -> dict[str, bool]:
    """Benjamini-Hochberg on held-out one-sided p-values for every admitted family (3 minutes)."""
    p: dict[str, float] = {}
    for family in admitted:
        wins = decided = 0
        for d in datasets:
            for hit in d.hits:
                if hit.family == family and hit.decision_open >= d.embargo_start:
                    o = _label(d, hit)[SCORE_MINUTES]
                    if o in (Outcome.WIN, Outcome.LOSS):
                        decided += 1
                        wins += o is Outcome.WIN
        if decided:
            p[family] = one_sided_binomial_p(wins, decided)
    return benjamini_hochberg(p, FDR_Q) if p else {}


def combined_test(
    datasets: list[SymbolData], admitted: dict[str, Admitted]
) -> tuple[dict[int, Summary], int, int]:
    """Score the combined signal on test trades.

    Returns (summary per expiry, emitted count, conflict count).
    """
    labels: dict[int, list[Outcome]] = {m: [] for m in EXPIRY_MINUTES}
    emitted = conflicts = 0
    for d in datasets:
        groups: dict[int, dict[str, float]] = defaultdict(lambda: {"BUY": 0.0, "SELL": 0.0})
        for hit in d.hits:
            if hit.decision_open < d.embargo_start or hit.family not in admitted:
                continue
            groups[hit.decision_open][hit.direction] += admitted[hit.family].weight
        for decision_open, votes in groups.items():
            if votes["BUY"] > 0 and votes["SELL"] > 0:
                conflicts += 1
                continue
            direction = "BUY" if votes["BUY"] > 0 else "SELL"
            emitted += 1
            hit = Hit("combined", decision_open, direction)
            for m, outcome in _label(d, hit).items():
                labels[m].append(outcome)
    summaries = {}
    for m in EXPIRY_MINUTES:
        summaries[m] = summarise(
            [_result(o, m) for o in labels[m]], m * 60
        )
    return summaries, emitted, conflicts


def _result(outcome: Outcome, minutes: int) -> Result:
    return Result(Signal(0, "BUY"), minutes * 60, outcome)


def per_family_test(
    datasets: list[SymbolData], families: list[str]
) -> dict[str, dict[int, Summary]]:
    """Held-out test trades per family, at every expiry (for the report only)."""
    result: dict[str, dict[int, Summary]] = {}
    for family in families:
        per_m: dict[int, list[Outcome]] = {m: [] for m in EXPIRY_MINUTES}
        for d in datasets:
            for hit in d.hits:
                if hit.family == family and hit.decision_open >= d.embargo_start:
                    for m, outcome in _label(d, hit).items():
                        per_m[m].append(outcome)
        result[family] = {
            m: summarise([_result(o, m) for o in per_m[m]], m * 60) for m in EXPIRY_MINUTES
        }
    return result


STRATEGY_1 = "strategy_1"
# Strategy 1 uses the source defaults only (SOURCE_PARAMS), never tuned on this data.
# Strategy 2 is not evaluated here: the live strategy is FIBO REI DAS BINARIAS (fibo_levels).
DEFAULT_STRATEGIES = (STRATEGY_1, "strategy_3", "strategy_4", "strategy_5", "strategy_6",
                      "strategy_7", "strategy_2_proposed")
# Strategy 2 is the FIBO REI DAS BINARIAS strategy (fibo_levels), live on the dashboard. The
# emitter does not evaluate it. The legacy EMA variant (strategy_2_proposed) is still
# evaluated for history only.
BLOCKED_STRATEGIES = {"strategy_2": "not evaluated by the emitter; FIBO REI DAS BINARIAS "
                                    "is live on the dashboard"}
PROPOSED_STRATEGIES = ("strategy_2_proposed",)
PROPOSED_FAMILY_SUFFIXES = ("td_reversal_sell", "td_reversal_buy")


def is_proposed(family: str) -> bool:
    """True for any family built on a proposal that is not the owner's source."""
    strategy = family.split(".", 1)[0]
    return strategy in PROPOSED_STRATEGIES or family.endswith(PROPOSED_FAMILY_SUFFIXES)


def run(conn: sqlite3.Connection, instrument_ids: list[int],
        strategies: tuple[str, ...] = DEFAULT_STRATEGIES) -> dict[str, object]:
    window = shared_window(conn, instrument_ids)
    datasets = []
    if window is not None:
        for iid in instrument_ids:
            d = _symbol_data(conn, iid, strategies, window)
            if d is not None:
                datasets.append(d)
    stats = train_stats(datasets)
    admitted = select(stats)
    combined, emitted, conflicts = combined_test(datasets, admitted)
    correction = correction_report(stats)
    families = sorted({h.family for d in datasets for h in d.hits})
    return {
        "datasets": datasets,
        "symbols": len(datasets),
        "train_stats": stats,
        "admitted": admitted,
        "correction": correction,
        "held_out_fdr": held_out_fdr(datasets, admitted),
        "combined": combined,
        "emitted": emitted,
        "conflicts": conflicts,
        "per_family_test": per_family_test(datasets, families),
    }
