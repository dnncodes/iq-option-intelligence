"""Command line: python -m app.notify [--check | --once | --poll SECONDS]

--check   read-only: confirm the bot token works. Posts nothing.
--once    one pass, then exit (useful for testing).
default   run continuously, every --poll seconds (default 5).
Posting happens only when TELEGRAM_ENABLED=true in .env; otherwise this is a dry run.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys

from app.config import get_settings, sqlite_path
from app.dashboard import build_dashboard, expiration_seconds
from app.logging_setup import configure_logging, register_secret
from app.market.catalogue import EUR_USD
from app.notify.service import Notifier, NotifyConfig, run_forever
from app.notify.telegram import TelegramBot, TelegramError
from app.storage.bars import SecondBarRepository


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.notify")
    parser.add_argument("--check", action="store_true", help="confirm the bot token, post nothing")
    parser.add_argument("--once", action="store_true", help="run one pass and exit")
    parser.add_argument("--poll", type=float, default=5.0, help="seconds between passes")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)
    # httpx logs every request URL at INFO, and the URL contains the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    register_secret(token)
    if token is None or settings.telegram_chat_id is None:
        print("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env", file=sys.stderr)
        return 2

    if args.check:
        bot = TelegramBot(token, settings.telegram_chat_id)
        try:
            print(f"Bot ok: @{bot.check()}. Nothing was posted.")
        except TelegramError as exc:
            print(f"Bot check failed: {exc}", file=sys.stderr)
            return 1
        finally:
            bot.close()
        return 0

    mode = settings.telegram_mode
    sender = None
    if mode == "off":
        logging.getLogger(__name__).warning(
            "TELEGRAM_MODE=off: nothing is posted to Telegram.")
    elif settings.telegram_enabled:
        sender = TelegramBot(token, settings.telegram_chat_id)
    else:
        logging.getLogger(__name__).warning(
            "DRY RUN: TELEGRAM_ENABLED is not true. Messages are logged, not posted.")
    logging.getLogger(__name__).info("TELEGRAM_MODE=%s, posting=%s", mode, sender is not None)

    conn = sqlite3.connect(str(sqlite_path(settings.database_url)), isolation_level=None,
                           timeout=10)
    try:
        SecondBarRepository(conn)  # applies pending migrations, including the delivery log
        expiration = settings.telegram_expiration

        def snapshot(now: int) -> dict:
            # The same evaluation the API serves: Telegram can only post what the dashboard shows.
            return build_dashboard(conn, EUR_USD.active_id, "M1", expiration, now,
                                   settings.min_strategy_convergence)

        notifier = Notifier(conn, NotifyConfig(
            active_id=EUR_USD.active_id,
            expiry_seconds=expiration_seconds(expiration),
        ), sender, snapshot, mode=mode)
        if args.once:
            notifier.step()
        else:
            run_forever(notifier, args.poll)
    except KeyboardInterrupt:
        pass
    finally:
        conn.close()
        if sender is not None:
            sender.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
