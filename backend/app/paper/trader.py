"""Paper trader: simulated trades on the emitter's signal, settled from stored candles.

Rules, each a deliberate choice:
- One open trade at a time. A new trade waits until the last one has settled.
- Only a fresh signal opens a trade: the decision candle must close within the emitter's own
  age limit, measured by this process's clock, not by the file's own stale flag alone.
- The entry is the open of the candle after the decision candle, and the exit is the close at
  expiry. Both come from the same `label_minutes` rule the emitter uses, so the paper results and
  the emitter's statistics are computed the same way.
- A trade whose exit never appears is settled as UNRESOLVED with zero profit and loss after a
  grace period, so one missing candle cannot hold the account open forever.
- Every trade keeps the emitter's flags (`passes_pass_mark`, `proposed`), so the page can show
  pass-mark trades separately from the rest. Nothing is hidden or reclassified.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.evaluation.minute_replay import MINUTE, label_minutes
from app.evaluation.outcomes import Outcome, Signal
from app.paper.ledger import pnl_for, stake_for

MAX_SIGNAL_AGE_SECONDS = 15 * 60
MAX_EXPIRY_MINUTES = 60


@dataclass(frozen=True)
class PaperConfig:
    account_name: str = "paper-main"
    starting_balance: float = 10_000.0
    stake_percent: float = 1.0
    payout: float = 0.80
    grace_seconds: int = 600


def _signal_from_file(path: Path) -> dict[str, Any] | None:
    """The emitter's signal, validated field by field. A damaged or partial file yields None."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    sig = raw.get("signal") if isinstance(raw, dict) else None
    if not isinstance(sig, dict):
        return None
    checks = (
        isinstance(sig.get("family"), str),
        sig.get("direction") in ("BUY", "SELL"),
        isinstance(sig.get("instrument_id"), int)
        and not isinstance(sig.get("instrument_id"), bool),
        isinstance(sig.get("expiry_minutes"), int)
        and not isinstance(sig.get("expiry_minutes"), bool)
        and 1 <= sig["expiry_minutes"] <= MAX_EXPIRY_MINUTES,
        isinstance(sig.get("decision_candle_open_utc"), str),
        isinstance(sig.get("passes_pass_mark"), bool),
        isinstance(sig.get("family_is_proposed"), bool),
    )
    return sig if all(checks) else None


def _decision_open(text: str) -> int | None:
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return int(parsed.astimezone(UTC).timestamp())


class PaperTrader:
    def __init__(self, conn: sqlite3.Connection, config: PaperConfig, emitter_path: Path,
                 clock: Callable[[], float]) -> None:
        self._conn = conn
        self._config = config
        self._path = emitter_path
        self._clock = clock

    def ensure_account(self) -> int:
        """The single paper account, created on first use. Its settings are then fixed."""
        row = self._conn.execute(
            "SELECT account_id FROM paper_accounts WHERE name = ?",
            (self._config.account_name,)).fetchone()
        if row:
            return int(row[0])
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO paper_accounts (name, starting_balance, payout) VALUES (?, ?, ?)",
                (self._config.account_name, self._config.starting_balance,
                 self._config.payout))
        return int(cur.lastrowid or 0)

    def balance(self, account_id: int) -> float:
        row = self._conn.execute(
            "SELECT a.starting_balance + COALESCE(SUM(t.pnl), 0) FROM paper_accounts a "
            "LEFT JOIN paper_trades t ON t.account_id = a.account_id AND t.status = 'SETTLED' "
            "WHERE a.account_id = ?", (account_id,)).fetchone()
        return round(float(row[0]), 2)

    def step(self) -> dict[str, Any]:
        """Settle what is due, then open a trade if a fresh signal allows one."""
        account_id = self.ensure_account()
        settled = self._settle_due(account_id)
        opened = self._open_if_allowed(account_id)
        return {"settled": settled, "opened": opened}

    # --- opening -----------------------------------------------------------------------------

    def _open_if_allowed(self, account_id: int) -> str | None:
        if self._conn.execute(
                "SELECT 1 FROM paper_trades WHERE account_id = ? AND status = 'OPEN'",
                (account_id,)).fetchone():
            return None
        sig = _signal_from_file(self._path)
        if sig is None:
            return None
        decision_open = _decision_open(sig["decision_candle_open_utc"])
        if decision_open is None:
            return None
        if decision_open % MINUTE:
            return None
        now = self._clock()
        if now - (decision_open + MINUTE) > MAX_SIGNAL_AGE_SECONDS:
            return None
        expiry = sig["expiry_minutes"]
        key = (f"{sig['family']}|{sig['instrument_id']}|{decision_open}|"
               f"{sig['direction']}|{expiry}")
        if self._conn.execute("SELECT 1 FROM paper_trades WHERE signal_key = ?",
                              (key,)).fetchone():
            return None
        opens, _ = self._minute_prices(sig["instrument_id"])
        entry = opens.get(decision_open + MINUTE)
        if entry is None:
            return None  # the entry candle is not stored yet; try again on the next step
        balance = self.balance(account_id)
        stake = stake_for(balance, self._config.stake_percent)
        if stake <= 0:
            return None
        payout = self._payout(account_id)
        with self._conn:
            self._conn.execute(
                """INSERT INTO paper_trades (account_id, signal_key, family, instrument_id,
                   direction, decision_open, expiry_minutes, passes_pass_mark, proposed, stake,
                   payout, entry_price, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')""",
                (account_id, key, sig["family"], sig["instrument_id"], sig["direction"],
                 decision_open, expiry, int(sig["passes_pass_mark"]),
                 int(sig["family_is_proposed"]), stake, payout, entry))
        return key

    # --- settling ----------------------------------------------------------------------------

    def _settle_due(self, account_id: int) -> int:
        now = self._clock()
        rows = self._conn.execute(
            """SELECT trade_id, instrument_id, direction, decision_open, expiry_minutes, stake,
                      payout FROM paper_trades WHERE account_id = ? AND status = 'OPEN'""",
            (account_id,)).fetchall()
        count = 0
        for trade_id, inst, direction, decision_open, expiry, stake, payout in rows:
            exit_at = decision_open + MINUTE * expiry
            opens, closes = self._minute_prices(int(inst))
            labelled = label_minutes(Signal(decision_open + MINUTE - 1, direction),
                                     decision_open, opens, closes, expiry)
            outcome = labelled.outcome
            if outcome == Outcome.UNRESOLVED:
                if now < exit_at + self._config.grace_seconds:
                    continue
                exit_price = None
            else:
                exit_price = closes.get(exit_at)
            result = str(outcome.value if isinstance(outcome, Outcome) else outcome)
            pnl = pnl_for(result, float(stake), float(payout))
            with self._conn:
                self._conn.execute(
                    """UPDATE paper_trades SET status = 'SETTLED', outcome = ?, pnl = ?,
                       exit_price = ?, settled_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                       WHERE trade_id = ?""",
                    (result, pnl, exit_price, trade_id))
            count += 1
        return count

    # --- helpers -----------------------------------------------------------------------------

    def _payout(self, account_id: int) -> float:
        row = self._conn.execute("SELECT payout FROM paper_accounts WHERE account_id = ?",
                                 (account_id,)).fetchone()
        return float(row[0])

    def _minute_prices(self, instrument_id: int) -> tuple[dict[int, float], dict[int, float]]:
        rows = self._conn.execute(
            """SELECT from_ts, open, close FROM candles_history
               WHERE instrument_id = ? AND size = ?""", (instrument_id, MINUTE)).fetchall()
        return ({int(ts): float(o) for ts, o, _ in rows},
                {int(ts): float(c) for ts, _, c in rows})
