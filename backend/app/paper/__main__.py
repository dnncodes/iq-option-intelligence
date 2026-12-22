"""Run the paper trader: `python -m app.paper [--once] [--poll SECONDS]`.

Simulated only. It reads the emitter's output file and stored candles, writes its own paper
tables, and never contacts a broker or an IQ Option account.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from pathlib import Path

from app.config import get_settings, sqlite_path
from app.emitted import DEFAULT_PATH
from app.paper.trader import PaperConfig, PaperTrader
from app.storage.bars import SecondBarRepository

log = logging.getLogger("app.paper")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.paper", description=__doc__)
    parser.add_argument("--once", action="store_true", help="run one step and exit")
    parser.add_argument("--poll", type=float, default=30.0, help="seconds between steps")
    parser.add_argument("--emitter", type=Path, default=DEFAULT_PATH,
                        help="the emitter's output file (read only)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = get_settings()
    conn = sqlite3.connect(str(sqlite_path(settings.database_url)), isolation_level=None,
                           timeout=10)
    try:
        SecondBarRepository(conn)  # applies pending migrations, including the paper tables
        trader = PaperTrader(conn, PaperConfig(
            starting_balance=settings.paper_start_balance,
            stake_percent=settings.paper_stake_percent,
            payout=settings.paper_payout,
        ), args.emitter, clock=time.time)
        log.info("paper trader started: simulated only, payout assumed at %.2f",
                 settings.paper_payout)
        while True:
            try:
                result = trader.step()
                if result["opened"]:
                    log.info("opened paper trade %s", result["opened"])
                if result["settled"]:
                    log.info("settled %d paper trade(s)", result["settled"])
            except sqlite3.Error as exc:
                log.warning("database busy or unavailable, retrying (%s)", type(exc).__name__)
            if args.once:
                return 0
            time.sleep(args.poll)
    except KeyboardInterrupt:
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
