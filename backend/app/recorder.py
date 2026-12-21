"""Record live one-second bars for EUR/USD (active 1861) into SQLite.

Requires MARKET_DATA_ENABLED=true. Run from the backend folder:

    python -m app.recorder --seconds 60

Stop with Ctrl+C. Bars already written are kept.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import sqlite3
from pathlib import Path

from app.config import get_settings, sqlite_path
from app.logging_setup import configure_logging
from app.market.catalogue import EUR_USD
from app.market.iq_adapter import IQLiveAdapter
from app.storage.bars import SecondBarRepository, persist_bars

log = logging.getLogger(__name__)


def _db_path(database_url: str) -> Path:
    path = sqlite_path(database_url)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


async def _health_log(adapter: IQLiveAdapter, repo: SecondBarRepository,
                      stop: asyncio.Event, interval: float) -> None:
    """Log one status line per interval so an unattended run can be audited."""
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), interval)
        except TimeoutError:
            log.info(
                "health state=%s bars=%d rejected=%d dropped=%d reconnects=%d stored=%d stale=%s",
                adapter.state, adapter.bars_received, adapter.frames_rejected,
                adapter.bars_dropped, adapter.reconnects,
                repo.count(EUR_USD.active_id), adapter.is_stale(60.0),
            )


async def _settle(task: asyncio.Task, name: str, timeout: float = 10.0):
    """Await a task during shutdown. A failure is logged and never stops the cleanup."""
    try:
        return await asyncio.wait_for(task, timeout)
    except Exception:  # includes a task that did not finish in time
        log.exception("%s task did not finish cleanly", name)
        return None


async def record(seconds: float | None, health_interval: float = 300.0) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.iq_ssid is None:
        raise RuntimeError("IQ_SSID is not set")
    adapter = IQLiveAdapter(
        settings.iq_ws_endpoint,
        settings.iq_ssid.get_secret_value(),
        [EUR_USD.active_id],
        enabled=settings.market_data_enabled,
    )
    conn = sqlite3.connect(str(_db_path(settings.database_url)), isolation_level=None, timeout=30)
    # WAL lets the API, the notifier and the emitter read while this process writes. In the
    # default journal mode a long read (an emitter run) blocks every write.
    conn.execute("PRAGMA journal_mode=WAL")
    repo = SecondBarRepository(conn)
    stop = asyncio.Event()
    runner = asyncio.create_task(adapter.run())
    writer = asyncio.create_task(persist_bars(adapter, repo, stop))
    health = asyncio.create_task(_health_log(adapter, repo, stop, health_interval))
    try:
        # Wait for the time limit, or for the feed to end on its own (auth failure,
        # open circuit), so a dead feed is not left running silently.
        await asyncio.wait({runner, writer}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
        if runner.done():
            log.error("feed ended before the time limit: state=%s", adapter.state)
        if writer.done():
            # Never carry on receiving bars that nothing is storing.
            log.error("storage writer stopped unexpectedly: %r", writer.exception())
    except asyncio.CancelledError:
        pass
    finally:
        adapter.stop()
        await _settle(runner, "feed")
        stop.set()
        written = await _settle(writer, "writer") or 0
        await _settle(health, "health")
        log.info("recorded %d rows; total stored for %d: %d", written, EUR_USD.active_id,
                 repo.count(EUR_USD.active_id))
        conn.close()
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Record live one-second bars.")
    parser.add_argument("--seconds", type=float, default=None, help="stop after N seconds")
    parser.add_argument("--health-interval", type=float, default=300.0,
                        help="seconds between health log lines")
    args = parser.parse_args()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(record(args.seconds, args.health_interval))


if __name__ == "__main__":
    main()
