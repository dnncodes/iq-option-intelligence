"""Decide what to post, post it once, and record every delivery.

Rules:
- The only signal source is the dashboard's final signal, the same snapshot the API serves.
  A signal is posted only when its direction is BUY or SELL, every validation gate passes
  (`failed_gate` is None), and the feed is LIVE. Each signal has a unique key, posted at most once.
- A signal older than `max_signal_age_seconds` is skipped, never backfilled, so a
  restart cannot post old signals.
- A result is posted once its expiry has passed and its prices are complete (or the
  grace period has run out, in which case it is posted as NO RESULT).
- In dry-run (no sender) nothing is written to the database and nothing is sent; the
  decisions are logged instead.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from app.evaluation.outcomes import Outcome, label
from app.evaluation.outcomes import Signal as OutcomeSignal
from app.market.candles import SecondBar
from app.notify.messages import result_message, signal_message
from app.notify.telegram import MAX_ATTEMPTS, TelegramError

logger = logging.getLogger(__name__)

# The combined signal's identity in the delivery log. It is not one strategy's name.
COMBINED_ID = "combined"
COMBINED_NAME = "Combined consensus (all validation gates passed)"


class Sender(Protocol):
    def send(self, text: str) -> int: ...


@dataclass(frozen=True)
class NotifyConfig:
    active_id: int
    timeframe: str = "M1"
    expiry_seconds: int = 180
    max_signal_age_seconds: int = 90
    result_grace_seconds: int = 600


@dataclass(frozen=True)
class Record:
    instrument_id: int
    strategy_id: str
    signal_second: int
    expiry_seconds: int
    direction: str

    @property
    def signal_key(self) -> str:
        return self._key("SIGNAL")

    @property
    def result_key(self) -> str:
        return self._key("RESULT")

    def _key(self, kind: str) -> str:
        return (f"{kind}:{self.instrument_id}:{self.strategy_id}:"
                f"{self.signal_second}:{self.expiry_seconds}:{self.direction}")


class Notifier:
    def __init__(
        self,
        conn: sqlite3.Connection,
        config: NotifyConfig,
        sender: Sender | None,
        snapshot: Callable[[int], dict[str, Any]],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._conn = conn
        self._cfg = config
        self._sender = sender
        self._snapshot = snapshot  # now -> the dashboard payload: the single evaluation path
        self._clock = clock
        self._known: set[str] = set()        # keys handled in this process (dry or live)
        self._open: dict[str, Record] = {}   # dry-run signals awaiting a result
        self._attempts: Counter[str] = Counter()

    @property
    def live(self) -> bool:
        return self._sender is not None

    def step(self) -> list[str]:
        """One pass: post a fresh signal if there is one, then any due results."""
        now = int(self._clock())
        messages = self._post_signal(now)
        messages += self._post_results(now)
        return messages

    # -- signals -----------------------------------------------------------------

    def _post_signal(self, now: int) -> list[str]:
        snap = self._snapshot(now)
        fs = snap["final_signal"]
        direction = fs["direction"]
        minute_end = fs.get("minute_end")
        # Fail closed: any failed gate, a feed that is not LIVE, or no direction posts nothing.
        if (snap["feed"]["state"] != "LIVE" or fs["failed_gate"] is not None
                or direction not in ("BUY", "SELL") or minute_end is None):
            return []
        record = Record(
            instrument_id=self._cfg.active_id,
            strategy_id=COMBINED_ID,
            signal_second=int(minute_end) - 1,
            expiry_seconds=self._cfg.expiry_seconds,
            direction=direction,
        )
        if self._already_posted(record.signal_key):
            return []
        if now - (record.signal_second + 1) > self._cfg.max_signal_age_seconds:
            logger.info("skipped stale signal %s (not backfilled)", record.signal_key)
            return []
        text = signal_message(
            instrument=self._symbol(), strategy_name=COMBINED_NAME,
            direction=record.direction, expiry_seconds=record.expiry_seconds,
            signal_second=record.signal_second,
            groups=_groups_line(snap["consensus"]), breakdown=_breakdown(snap["strategies"]),
        )
        return self._deliver(record, record.signal_key, "SIGNAL", None, text)

    def _record_failure(self, record: Record, key: str, kind: str, outcome: Outcome | None,
                        error: str) -> None:
        """Dead letter: a delivery that exhausted its retries is kept, marked FAILED."""
        self._conn.execute(
            """INSERT INTO telegram_deliveries (delivery_key, kind, instrument_id, strategy_id,
               signal_second, expiry_seconds, direction, outcome, telegram_message_id,
               status, last_error)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'FAILED', ?)""",
            (key, kind, record.instrument_id, record.strategy_id, record.signal_second,
             record.expiry_seconds, record.direction,
             None if outcome is None else outcome.value, error[:500]),
        )
        self._known.add(key)


    # -- results -----------------------------------------------------------------

    def _post_results(self, now: int) -> list[str]:
        messages: list[str] = []
        for record in self._pending():
            exit_second = record.signal_second + 1 + record.expiry_seconds
            if now < exit_second:
                continue
            bars = self._bars(record.instrument_id, record.signal_second + 1, exit_second)
            grace_open = now < exit_second + self._cfg.result_grace_seconds
            if bars.get(exit_second) is None and grace_open:
                continue  # the exit bar may still arrive; wait before reporting a gap
            labelled = label(OutcomeSignal(record.signal_second, record.direction), bars,
                             record.expiry_seconds)
            entry = bars.get(record.signal_second + 1)
            exit_bar = bars.get(exit_second)
            text = result_message(
                instrument=self._symbol(), strategy_name=COMBINED_NAME,
                direction=record.direction, expiry_seconds=record.expiry_seconds,
                signal_second=record.signal_second, outcome=labelled.outcome,
                entry_price=entry.open if entry else None,
                exit_price=exit_bar.close if exit_bar else None,
            )
            messages += self._deliver(record, record.result_key, "RESULT",
                                      labelled.outcome, text)
        return messages

    # -- delivery ----------------------------------------------------------------

    def _deliver(self, record: Record, key: str, kind: str, outcome: Outcome | None,
                 text: str) -> list[str]:
        if self._sender is None:
            logger.info("DRY RUN %s %s (nothing sent)", kind, key)
            self._known.add(key)
            if kind == "SIGNAL":
                self._open[key] = record
            else:
                self._open.pop(record.signal_key, None)
            return [text]
        if self._attempts[key] >= MAX_ATTEMPTS:
            return []
        try:
            message_id = self._sender.send(text)
        except TelegramError as exc:
            self._attempts[key] += 1
            logger.warning("Telegram delivery failed for %s (attempt %d of %d): %s",
                           key, self._attempts[key], MAX_ATTEMPTS, exc)
            if self._attempts[key] >= MAX_ATTEMPTS:
                logger.error("giving up on %s after %d attempts; last error: %s",
                             key, MAX_ATTEMPTS, exc)
                self._record_failure(record, key, kind, outcome, str(exc))
            return []
        self._conn.execute(
            """INSERT INTO telegram_deliveries (delivery_key, kind, instrument_id, strategy_id,
               signal_second, expiry_seconds, direction, outcome, telegram_message_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (key, kind, record.instrument_id, record.strategy_id, record.signal_second,
             record.expiry_seconds, record.direction,
             None if outcome is None else outcome.value, message_id),
        )
        self._known.add(key)
        logger.info("posted %s %s", kind, key)
        return [text]

    # -- state ------------------------------------------------------------------

    def _already_posted(self, key: str) -> bool:
        if key in self._known:
            return True
        if not self.live:
            return False
        return self._conn.execute(
            "SELECT 1 FROM telegram_deliveries WHERE delivery_key = ?", (key,)
        ).fetchone() is not None

    def _pending(self) -> list[Record]:
        if not self.live:
            return list(self._open.values())
        rows = self._conn.execute(
            """SELECT d.instrument_id, d.strategy_id, d.signal_second, d.expiry_seconds, d.direction
               FROM telegram_deliveries d
               WHERE d.kind = 'SIGNAL' AND d.status = 'SENT' AND d.instrument_id = ?
                 AND NOT EXISTS (
                   SELECT 1 FROM telegram_deliveries r
                   WHERE r.kind = 'RESULT' AND r.instrument_id = d.instrument_id
                     AND r.strategy_id = d.strategy_id AND r.signal_second = d.signal_second
                     AND r.expiry_seconds = d.expiry_seconds AND r.direction = d.direction)
               ORDER BY d.signal_second""",
            (self._cfg.active_id,),
        ).fetchall()
        return [Record(int(r[0]), str(r[1]), int(r[2]), int(r[3]), str(r[4])) for r in rows]

    def _bars(self, instrument_id: int, start: int, end: int) -> dict[int, SecondBar]:
        rows = self._conn.execute(
            """SELECT second, open, high, low, close FROM second_bars
               WHERE instrument_id = ? AND second BETWEEN ? AND ?""",
            (instrument_id, start, end),
        ).fetchall()
        return {int(r[0]): SecondBar(active_id=instrument_id, second=int(r[0]), open=float(r[1]),
                                     high=float(r[2]), low=float(r[3]), close=float(r[4]),
                                     volume=None, phase=None) for r in rows}

    def _symbol(self) -> str:
        row = self._conn.execute(
            "SELECT canonical_symbol FROM instruments WHERE instrument_id = ?",
            (self._cfg.active_id,),
        ).fetchone()
        return str(row[0]) if row else str(self._cfg.active_id)


def _groups_line(consensus: dict[str, Any]) -> str:
    return (f"{consensus['buy']} buy, {consensus['sell']} sell, {consensus['neutral']} neutral "
            f"of {consensus['total_groups']} groups; {consensus['threshold']} must agree")


def _breakdown(strategies: list[dict[str, Any]]) -> tuple[str, ...]:
    return tuple(
        f"{s['name']}: {s['status'].lower()}" + ("" if s["direction"] is None
                                                  else f", {s['direction']}")
        for s in strategies)


def run_forever(notifier: Notifier, poll_seconds: float,
                sleep: Callable[[float], None] = time.sleep) -> None:
    while True:
        try:
            notifier.step()
        except sqlite3.Error as exc:
            # The recorder writes the same database; a busy moment must not stop posting.
            logger.warning("database unavailable (%s); retrying", type(exc).__name__)
        except Exception:  # noqa: BLE001 - one bad pass must never stop the notifier
            logger.exception("notifier pass failed; continuing")
        sleep(poll_seconds)
