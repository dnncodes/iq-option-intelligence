"""Short-expiry replay of Strategy 1 on stored one-minute candles (table candles_history).

Why this exists: the second-bar replay in replay.py needs many days of recorded seconds, and
the recorder has stored only a few thousand. The provider's historical one-minute candles
(get-candles v2) cover much longer, so the same strategy can be measured at 2, 3 and 5 minutes.

Labelling convention (documented, not tuned):
- A signal is decided at the close of the one-minute candle that opens at time T.
- Entry is the OPEN of the candle at T + 60 s.
- An N-minute expiry exits at the CLOSE of the candle at T + 60 * N s, so the trade lasts N minutes.
- BUY wins when exit > entry; SELL wins when exit < entry; equal prices are a TIE.
- A missing candle at either end is UNRESOLVED. Gaps are never filled.

Broker expiry rules are not verified (see docs/provider-verification.md), so results from this
module are not quotable as trading performance. Only whole-minute expiries are supported.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.contracts.models import Candle
from app.evaluation.defaults import QUALITY
from app.evaluation.optimise import candidates, select
from app.evaluation.outcomes import Labelled, Outcome, Signal
from app.evaluation.replay import EXPIRIES, Params, strategy_1_signals
from app.evaluation.stats import Summary, summarise

MINUTE = 60
# The expiry the candidate selection is scored on, in whole minutes, from the shared defaults.
SCORE_MINUTES = QUALITY.score_expiry_seconds // MINUTE
SOURCE_PARAMS = Params()


def load_candles(conn: sqlite3.Connection, active_id: int, size: int = MINUTE) -> list[Candle]:
    """Stored one-minute candles for one asset, oldest first. Only complete candles are stored."""
    rows = conn.execute(
        """SELECT from_ts, open, high, low, close, volume, source FROM candles_history
           WHERE instrument_id = ? AND size = ? ORDER BY from_ts""",
        (active_id, size),
    ).fetchall()
    candles: list[Candle] = []
    for ts, o, h, lo, cl, vol, source in rows:
        opened = datetime.fromtimestamp(int(ts), tz=UTC)
        candles.append(
            Candle(
                instrument_id=active_id,
                timeframe="M1",
                open_time=opened,
                close_time=opened + timedelta(seconds=MINUTE),
                open=o,
                high=h,
                low=lo,
                close=cl,
                volume=vol,
                is_complete=True,
                source=source,
            )
        )
    return candles


def label_minutes(
    signal: Signal,
    decision_open: int,
    opens: Mapping[int, float],
    closes: Mapping[int, float],
    expiry_minutes: int,
) -> Labelled:
    """Label one signal decided on the candle that opens at `decision_open` (epoch seconds)."""
    if expiry_minutes <= 0:
        raise ValueError("expiry_minutes must be positive")
    entry = opens.get(decision_open + MINUTE)
    exit_price = closes.get(decision_open + MINUTE * expiry_minutes)
    expiry_seconds = MINUTE * expiry_minutes
    if entry is None or exit_price is None:
        return Labelled(signal, expiry_seconds, Outcome.UNRESOLVED)
    if exit_price == entry:
        return Labelled(signal, expiry_seconds, Outcome.TIE)
    went_up = exit_price > entry
    won = went_up if signal.direction == "BUY" else not went_up
    return Labelled(signal, expiry_seconds, Outcome.WIN if won else Outcome.LOSS)


@dataclass(frozen=True)
class Prepared:
    candles: list[Candle]
    opens: dict[int, float]
    closes: dict[int, float]


def prepare(candles: Sequence[Candle]) -> Prepared:
    opens = {int(c.open_time.timestamp()): c.open for c in candles}
    closes = {int(c.open_time.timestamp()): c.close for c in candles}
    return Prepared(list(candles), opens, closes)


def labelled_for(
    prepared: Prepared, params: Params, expiry_minutes: int
) -> list[tuple[int, Labelled]]:
    """(decision open time, label) for every Strategy 1 signal under `params`."""
    out: list[tuple[int, Labelled]] = []
    for signal in strategy_1_signals(prepared.candles, params):
        decision_open = signal.second - (MINUTE - 1)  # the signal sits on the candle's last second
        out.append((decision_open, label_minutes(signal, decision_open, prepared.opens,
                                                 prepared.closes, expiry_minutes)))
    return out


@dataclass(frozen=True)
class SplitResult:
    train: dict[int, Summary]
    test: dict[int, Summary]


def split_summaries(
    prepared: Prepared, params: Params, train_fraction: float = QUALITY.train_fraction
) -> SplitResult:
    """Train and test summaries for every expiry, split by decision time with an embargo.

    The embargo keeps any trade still open at the cutoff out of the test period.
    """
    if not prepared.candles:
        empty = {e // MINUTE: Summary(e) for e in EXPIRIES}
        return SplitResult(empty, empty)
    first = int(prepared.candles[0].open_time.timestamp())
    last = int(prepared.candles[-1].open_time.timestamp())
    cutoff = first + int((last - first) * train_fraction)
    embargo = QUALITY.embargo_seconds
    train_s: dict[int, Summary] = {}
    test_s: dict[int, Summary] = {}
    for expiry_s in EXPIRIES:
        minutes = expiry_s // MINUTE
        labelled = labelled_for(prepared, params, minutes)
        train_items = [lab for t, lab in labelled if t < cutoff]
        test_items = [lab for t, lab in labelled if t >= cutoff + embargo]
        train_s[minutes] = summarise(train_items, expiry_s)
        test_s[minutes] = summarise(test_items, expiry_s)
    return SplitResult(train_s, test_s)


@dataclass(frozen=True)
class MinuteOptimisation:
    tried: int
    chosen: Params | None
    chosen_train: Summary | None
    chosen_test: Summary | None


def optimise_minutes(prepared: Prepared) -> MinuteOptimisation:
    """Grid from optimise.py, scored on the training period at SCORE_MINUTES, test read once."""
    grid = candidates()
    train_scores: dict[Params, Summary] = {}
    splits: dict[Params, SplitResult] = {}
    for p in grid:
        split = split_summaries(prepared, p)
        splits[p] = split
        train_scores[p] = split.train[SCORE_MINUTES]
    chosen = select(train_scores)
    if chosen is None:
        return MinuteOptimisation(len(grid), None, None, None)
    return MinuteOptimisation(
        tried=len(grid),
        chosen=chosen,
        chosen_train=train_scores[chosen],
        chosen_test=splits[chosen].test[SCORE_MINUTES],
    )
