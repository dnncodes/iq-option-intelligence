"""Walk-forward calibration of 3m / 4m / 5m expiries and chop / wick filters.

Candidate signals are the Strategy 1 crossovers replayed from recorded bars, the only validated
candidate source that exists. Every rule here is chosen on the TRAIN half and reported on the
TEST half, after an embargo, so no test trade influences a choice.

Nothing is invented: the expiries are the three the product asks for, the payout is a setting,
and the filter grid is the decile grid 10..90 applied to measured quantiles. Each result carries
its sample size, so a decision that rests on too few trades is reported as such.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from statistics import mean

from app.contracts.models import Candle
from app.evaluation.defaults import QUALITY
from app.evaluation.outcomes import Labelled, Outcome, label
from app.evaluation.replay import Prepared, prepare, strategy_1_signals
from app.evaluation.stats import Summary, breakeven_win_rate, embargoed_split, summarise

EXPIRIES_S: tuple[int, ...] = (180, 240, 300)  # 3m, 4m, 5m
MIN_SAMPLE = 50  # a bucket below this is never used to change a decision
ATR_PERIOD = 14
DECILES: tuple[int, ...] = tuple(range(10, 91, 10))


@dataclass(frozen=True)
class Features:
    """Measured properties of the candle that produced a signal."""

    range_over_atr: float | None  # chop: a candle much smaller than typical is dead chop
    wick_over_body: float | None  # spike / exhaustion: large wicks relative to the body


def features_for(candles: list[Candle]) -> dict[int, Features]:
    """Features keyed by the decision candle's close epoch (the signal's second + 1)."""
    ordered = sorted((c for c in candles if c.is_complete), key=lambda c: c.open_time)
    out: dict[int, Features] = {}
    trs: list[float] = []
    prev_close: float | None = None
    for c in ordered:
        tr = c.high - c.low if prev_close is None else max(
            c.high - c.low, abs(c.high - prev_close), abs(c.low - prev_close))
        prev_close = c.close
        trs.append(tr)
        window = trs[-ATR_PERIOD:]
        atr = mean(window) if len(window) == ATR_PERIOD else None
        rng = c.high - c.low
        body = abs(c.close - c.open)
        wick = rng - body
        out[int(c.close_time.timestamp())] = Features(
            range_over_atr=(rng / atr) if atr and atr > 0 else None,
            wick_over_body=(wick / body) if body > 0 else None,
        )
    return out


@dataclass(frozen=True)
class ExpiryRow:
    expiry_s: int
    summary: Summary
    win_rate: float | None
    lower_95: float | None
    breakeven: float
    profit_factor: float | None
    status: str  # "ok" or "insufficient_data"


def _pf(s: Summary, payout: float) -> float | None:
    if s.losses == 0:
        return None
    return (s.wins * payout) / s.losses


def expiry_table(test: dict[int, Summary], payout: float) -> dict[int, ExpiryRow]:
    be = breakeven_win_rate(payout)
    rows: dict[int, ExpiryRow] = {}
    for e in EXPIRIES_S:
        s = test[e]
        enough = s.decided >= MIN_SAMPLE
        iv = s.interval()
        rows[e] = ExpiryRow(e, s, s.win_rate, iv[0] if iv else None, be, _pf(s, payout),
                            "ok" if enough else "insufficient_data")
    return rows


def choose_expiry(train: dict[int, Summary], test: dict[int, Summary],
                  payout: float) -> dict[str, object]:
    """Fix one expiry for all regimes, chosen on TRAIN. It is activated only if it also beats
    breakeven on TEST with enough trades. Otherwise the status is insufficient_data."""
    eligible = [e for e in EXPIRIES_S if train[e].decided >= MIN_SAMPLE]
    if not eligible:
        return {"status": "insufficient_data", "expiry_s": None,
                "reason": f"no expiry has {MIN_SAMPLE} decided train trades"}
    best = max(eligible, key=lambda e: (train[e].win_rate or 0.0, -e))
    s = test[best]
    be = breakeven_win_rate(payout)
    if s.decided < MIN_SAMPLE:
        return {"status": "insufficient_data", "expiry_s": best,
                "reason": f"test sample {s.decided} below {MIN_SAMPLE}"}
    iv = s.interval()
    if iv is None or iv[0] <= be:
        return {"status": "no_edge", "expiry_s": best,
                "reason": "test lower 95% bound does not clear breakeven"}
    return {"status": "ok", "expiry_s": best,
            "reason": f"test win rate {s.win_rate:.3f}, lower 95% {iv[0]:.3f} > breakeven {be:.3f}"}


@dataclass
class FilterResult:
    metric: str
    cutoff: float | None
    keep: str  # "below" or "above"
    train_n: int
    test_n_all: int
    test_n_kept: int
    test_win_all: float | None
    test_win_kept: float | None
    enabled: bool
    reason: str


def _quantile(values: list[float], q: int) -> float:
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round((q / 100) * (len(ordered) - 1))))
    return ordered[idx]


def _wins(results: list[Labelled], expiry: int) -> tuple[int, int]:
    decided = [r for r in results if r.expiry_seconds == expiry
               and r.outcome in (Outcome.WIN, Outcome.LOSS)]
    return sum(1 for r in decided if r.outcome is Outcome.WIN), len(decided)


def calibrate_filter(metric: str, train_items: list[tuple[float, Labelled]],
                     test_items: list[tuple[float, Labelled]], expiry: int) -> FilterResult:
    """Pick the decile cutoff with the best TRAIN win rate that keeps >= MIN_SAMPLE trades,
    then check it on TEST. Enabled only if the TEST win rate rises and the kept TEST sample
    is still >= MIN_SAMPLE. No frequency floor is imposed here; the kept share is reported."""
    train_vals = [v for v, r in train_items if r.expiry_seconds == expiry
                  and r.outcome in (Outcome.WIN, Outcome.LOSS)]
    train_rs = [r for v, r in train_items if r.expiry_seconds == expiry
                and r.outcome in (Outcome.WIN, Outcome.LOSS)]
    test_rs = [r for v, r in test_items if r.expiry_seconds == expiry
               and r.outcome in (Outcome.WIN, Outcome.LOSS)]
    test_vals = [v for v, r in test_items if r.expiry_seconds == expiry
                 and r.outcome in (Outcome.WIN, Outcome.LOSS)]
    tw, tn = _wins(test_rs, expiry)
    base = (tw / tn) if tn else None
    if len(train_vals) < MIN_SAMPLE:
        return FilterResult(metric, None, "below", len(train_vals), tn, 0, base, None, False,
                            f"train sample {len(train_vals)} below {MIN_SAMPLE}")
    best: tuple[float, float, str] | None = None
    for d in DECILES:
        cut = _quantile(train_vals, d)
        for keep in ("below", "above"):
            kept = [r for v, r in zip(train_vals, train_rs, strict=True)
                    if (v <= cut if keep == "below" else v >= cut)]
            w, n = _wins(kept, expiry)
            if n < MIN_SAMPLE:
                continue
            rate = w / n
            if best is None or rate > best[0]:
                best = (rate, cut, keep)
    if best is None:
        return FilterResult(metric, None, "below", len(train_vals), tn, 0, base, None, False,
                            "no cutoff keeps enough train trades")
    _, cut, keep = best
    kept_test = [r for v, r in zip(test_vals, test_rs, strict=True)
                 if (v <= cut if keep == "below" else v >= cut)]
    kw, kn = _wins(kept_test, expiry)
    kept_rate = (kw / kn) if kn else None
    enabled = (kn >= MIN_SAMPLE and kept_rate is not None and base is not None
               and kept_rate > base)
    reason = ("out-of-sample win rate improves with enough trades" if enabled
              else "not enabled: out-of-sample sample or win-rate gain insufficient")
    return FilterResult(metric, cut, keep, len(train_vals), tn, kn, base, kept_rate, enabled,
                        reason)


@dataclass
class AssetCalibration:
    active_id: int
    bars: int
    signals: int
    expiries: dict[int, ExpiryRow]
    expiry_choice: dict[str, object]
    filters: list[FilterResult] = field(default_factory=list)


def calibrate_asset(conn: sqlite3.Connection, active_id: int, payout: float,
                    train_fraction: float = QUALITY.train_fraction) -> AssetCalibration:
    prepared: Prepared | None = prepare(conn, active_id)
    if prepared is None:
        empty = {e: Summary(e) for e in EXPIRIES_S}
        return AssetCalibration(active_id, 0, 0, expiry_table(empty, payout),
                                {"status": "insufficient_data", "expiry_s": None,
                                 "reason": "no recorded bars"})
    signals = strategy_1_signals(prepared.candles)
    by_second = prepared.by_second
    labelled = [(s, label(s, by_second, e)) for s in signals for e in EXPIRIES_S]
    # Walk-forward split on the signal time, embargo covers the longest expiry plus one candle.
    embargo = max(EXPIRIES_S) + 60
    train_s, test_s = embargoed_split(
        [s for s in signals], key=lambda s: s.second,
        train_fraction=train_fraction, embargo_seconds=embargo)
    train_set = {id(s) for s in train_s}
    train_rs = [r for s, r in labelled if id(s) in train_set]
    test_set = {id(s) for s in test_s}
    test_rs = [r for s, r in labelled if id(s) in test_set]
    train_sum = {e: summarise(train_rs, e) for e in EXPIRIES_S}
    test_sum = {e: summarise(test_rs, e) for e in EXPIRIES_S}

    feats = features_for(prepared.candles)
    filters: list[FilterResult] = []
    chosen = choose_expiry(train_sum, test_sum, payout)
    expiry = chosen["expiry_s"]
    if isinstance(expiry, int):
        for metric in ("range_over_atr", "wick_over_body"):
            tr_items = _with_feature(train_s, labelled, feats, metric)
            te_items = _with_feature(test_s, labelled, feats, metric)
            filters.append(calibrate_filter(metric, tr_items, te_items, expiry))
    return AssetCalibration(active_id, len(by_second), len(signals),
                            expiry_table(test_sum, payout), chosen, filters)


def _with_feature(items, labelled, feats, metric) -> list[tuple[float, Labelled]]:
    """(feature value, labelled trade) for every trade whose signal is in `items`."""
    ids = {id(s) for s in items}
    out: list[tuple[float, Labelled]] = []
    for s, r in labelled:
        if id(s) not in ids:
            continue
        f = feats.get(s.second + 1)
        v = None if f is None else getattr(f, metric)
        if v is not None:
            out.append((v, r))
    return out


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def report(results: dict[int, AssetCalibration]) -> str:
    lines: list[str] = []
    for asset_id, c in results.items():
        lines.append(f"asset {asset_id}: bars={c.bars} signals={c.signals}")
        lines.append("  expiry  test_n  wins  win_rate  lower95  breakeven  profit_factor  status")
        for e in EXPIRIES_S:
            r = c.expiries[e]
            lines.append(
                f"  {e // 60}m    {r.summary.decided:>6}  {r.summary.wins:>4}  "
                f"{_fmt(r.win_rate):>8}  {_fmt(r.lower_95):>7}  {_fmt(r.breakeven):>9}  "
                f"{_fmt(r.profit_factor):>13}  {r.status}")
        lines.append(f"  expiry decision: {c.expiry_choice['status']} "
                     f"(expiry {c.expiry_choice['expiry_s']}s) - {c.expiry_choice['reason']}")
        for f in c.filters:
            lines.append(f"  filter {f.metric}: cutoff={_fmt(f.cutoff)} keep={f.keep} "
                         f"train_n={f.train_n} test_all={f.test_n_all} "
                         f"test_kept={f.test_n_kept} base={_fmt(f.test_win_all)} "
                         f"kept={_fmt(f.test_win_kept)} enabled={f.enabled} ({f.reason})")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse

    from app.config import get_settings, parse_asset_ids, sqlite_path
    from app.logging_setup import configure_logging

    parser = argparse.ArgumentParser(description="Walk-forward calibration (read-only).")
    parser.add_argument("--assets", default=None, help="comma-separated ids; default ASSETS")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level)
    ids = parse_asset_ids(args.assets or settings.assets)
    conn = sqlite3.connect(str(sqlite_path(settings.database_url)), timeout=30)
    try:
        results = {a: calibrate_asset(conn, a, settings.paper_payout) for a in ids}
    finally:
        conn.close()
    print(report(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
