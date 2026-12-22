"""FastAPI application entry point.

Read-only JSON endpoints under /api (health, configuration status, instruments, dashboard,
performance, emitted candidate, signal history). When the frontend has been built, the same
process serves it, so one command runs the whole app on one origin. No endpoint writes data
or places an order.
"""

from __future__ import annotations

import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import get_settings
from app.dashboard import (
    DatabaseMissingError,
    build_dashboard,
    cached_history_summary,
    expiration_seconds,
    feed_status,
    open_readonly,
)
from app.emitted import DEFAULT_PATH as EMITTED_PATH
from app.emitted import read_emitted
from app.history import MAX_LIMIT, read_history
from app.logging_setup import configure_logging, register_secret
from app.market.catalogue_sync import read_instruments
from app.paper.report import paper_report


def _open_or_503(database_url: str) -> sqlite3.Connection:
    """Open the read-only database or answer 503 with a reason; never a silent empty result."""
    try:
        return open_readonly(database_url)
    except (DatabaseMissingError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

# Sent with every response. The page loads only its own scripts and styles and calls only its
# own origin, and it cannot be framed. The API docs page loads its viewer from a CDN, so it is
# the one path left without a content policy.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
}
_CONTENT_POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


def create_app(emitted_path: Path | None = None, frontend_dist: Path | None = None) -> FastAPI:
    settings = get_settings()
    signal_file = emitted_path or EMITTED_PATH
    dist = frontend_dist or FRONTEND_DIST
    configure_logging(settings.log_level)
    for secret in (
        settings.iq_ssid,
        settings.iq_password,
        settings.app_secret_key,
    ):
        if secret is not None:
            register_secret(secret.get_secret_value())

    app = FastAPI(
        title="IQ Option AI Trading Intelligence",
        version=__version__,
        description="Signal generation only. No order execution.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def security_headers(request, call_next):  # noqa: ANN001
        response = await call_next(request)
        for name, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if not request.url.path.startswith(_DOCS_PATHS):
            response.headers.setdefault("Content-Security-Policy", _CONTENT_POLICY)
        return response

    @app.get("/api/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/config/status", tags=["system"])
    async def config_status() -> dict[str, object]:
        # Reports presence only. Secret values are never returned.
        return {
            "market_data_enabled": settings.market_data_enabled,
            "credentials_configured": {
                "iq_ssid": settings.iq_ssid is not None,
                "iq_email": settings.iq_email is not None,
                "iq_password": settings.iq_password is not None,
            },
            "min_strategy_convergence": settings.min_strategy_convergence,
            "data_buffer_size": settings.data_buffer_size,
        }

    @app.get("/api/instruments", tags=["market"])
    async def instruments() -> list[dict]:
        # Read-only catalogue with each symbol's latest scan. Never hits the provider.
        return read_instruments(settings.database_url)

    # Plain def: these run in FastAPI's threadpool, so SQLite reads and the replay never
    # block the event loop that serves health and catalogue requests.
    @app.get("/api/dashboard", tags=["market"])
    def dashboard(
        asset: int = Query(default=1861, ge=1),
        timeframe: Literal["M1", "M5", "M15", "M30", "H1"] = "M1",
        expiration: Literal["1m", "2m", "3m", "5m", "10m", "15m"] = "3m",
    ) -> dict:
        # Read-only: derives every value from stored evidence; never contacts the provider.
        conn = _open_or_503(settings.database_url)
        try:
            return build_dashboard(conn, asset, timeframe, expiration, int(time.time()),
                                   settings.min_strategy_convergence)
        finally:
            conn.close()

    @app.get("/api/performance", tags=["market"])
    def performance(
        asset: int = Query(default=1861, ge=1),
        expiration: Literal["1m", "2m", "3m", "5m", "10m", "15m"] = "3m",
    ) -> dict:
        conn = _open_or_503(settings.database_url)
        try:
            s = cached_history_summary(conn, asset, expiration_seconds(expiration))
        finally:
            conn.close()
        interval = s.interval()
        return {"asset": asset, "expiration": expiration, "strategy": "strategy_1",
                "summary": {"decided": s.decided, "wins": s.wins, "losses": s.losses,
                            "ties": s.ties, "unresolved": s.unresolved,
                            "win_rate": s.win_rate,
                            "interval": list(interval) if interval else None}}

    @app.get("/api/emitted", tags=["market"])
    def emitted() -> dict:
        # The emitter's last output, labelled. Reads one file and the catalogue; no provider call.
        conn = _open_or_503(settings.database_url)
        try:
            symbols = {int(r[0]): str(r[1]) for r in conn.execute(
                "SELECT instrument_id, canonical_symbol FROM instruments")}
        finally:
            conn.close()
        return read_emitted(signal_file, datetime.now(UTC), symbols)

    @app.get("/api/history", tags=["market"])
    def history(
        asset: int = Query(default=1861, ge=1),
        limit: int = Query(default=100, ge=1, le=MAX_LIMIT),
        offset: int = Query(default=0, ge=0),
    ) -> dict:
        # Signals that were emitted and how they resolved, with the feed state for context.
        conn = _open_or_503(settings.database_url)
        try:
            body = read_history(conn, limit, offset)
            body["feed"] = feed_status(conn, asset, int(time.time()))
        finally:
            conn.close()
        return body

    @app.get("/api/paper", tags=["paper"])
    def paper() -> dict:
        # The paper account's report. Read only: the paper trader writes it, the API never does.
        conn = _open_or_503(settings.database_url)
        try:
            return paper_report(conn)
        except sqlite3.OperationalError:
            return {"available": False,
                    "reason": "Paper tables are not created yet. Run the paper trader once."}
        finally:
            conn.close()

    # Mounted last so every /api route above wins. The router is hash based, so no fallback
    # route is needed. Without a build the API still runs and the dashboard dev server is used.
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

    return app


app = create_app()
