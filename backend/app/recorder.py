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

from app.config import get_settings
from app.logging_setup import configure_logging
from app.market.catalogue import EUR_USD
from app.market.iq_adapter import IQLiveAdapter
from app.storage.bars import SecondBarRepository, persist_bars

log = logging.getLogger(__name__)


def _db_path(database_url: str) -> Path:
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise ValueError("only sqlite:/// URLs are supported")
    path = Path(database_url[len(prefix):])
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


async def record(seconds: float | None) -> int:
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
    conn = sqlite3.connect(str(_db_path(settings.database_url)), isolation_level=None)
    repo = SecondBarRepository(conn)
    stop = asyncio.Event()
    runner = asyncio.create_task(adapter.run())
    writer = asyncio.create_task(persist_bars(adapter, repo, stop))
    try:
        if seconds is None:
            await asyncio.Event().wait()
        else:
            await asyncio.sleep(seconds)
    except asyncio.CancelledError:
        pass
    finally:
        adapter.stop()
        await asyncio.wait_for(runner, 10)
        stop.set()
        written = await asyncio.wait_for(writer, 10)
        log.info("recorded %d rows; total stored for %d: %d", written, EUR_USD.active_id,
                 repo.count(EUR_USD.active_id))
        conn.close()
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Record live one-second bars.")
    parser.add_argument("--seconds", type=float, default=None, help="stop after N seconds")
    args = parser.parse_args()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(record(args.seconds))


if __name__ == "__main__":
    main()
