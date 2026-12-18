"""FastAPI application entry point.

Phase 1 exposes only health and configuration-status endpoints. No market
data, strategy or signal endpoints exist yet.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.config import get_settings
from app.dashboard import (
    DatabaseMissingError,
    build_dashboard,
    expiration_seconds,
    open_readonly,
)
from app.evaluation.replay import history_summary
from app.logging_setup import configure_logging, register_secret
from app.market.catalogue_sync import read_instruments


def _open_or_503(database_url: str) -> sqlite3.Connection:
    """Open the read-only database or answer 503 with a reason; never a silent empty result."""
    try:
        return open_readonly(database_url)
    except (DatabaseMissingError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def create_app() -> FastAPI:
    settings = get_settings()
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
            s = history_summary(conn, asset, expiration_seconds(expiration))
        finally:
            conn.close()
        interval = s.interval()
        return {"asset": asset, "expiration": expiration, "strategy": "strategy_1",
                "summary": {"decided": s.decided, "wins": s.wins, "losses": s.losses,
                            "ties": s.ties, "unresolved": s.unresolved,
                            "win_rate": s.win_rate,
                            "interval": list(interval) if interval else None}}

    return app


app = create_app()
