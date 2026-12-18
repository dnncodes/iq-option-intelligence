"""FastAPI application entry point.

Phase 1 exposes only health and configuration-status endpoints. No market
data, strategy or signal endpoints exist yet.
"""

from __future__ import annotations

import time
from typing import Literal

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.config import get_settings
from app.dashboard import build_dashboard, expiration_seconds, open_readonly
from app.evaluation.replay import history_summary
from app.logging_setup import configure_logging, register_secret
from app.market.catalogue_sync import read_instruments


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

    @app.get("/api/dashboard", tags=["market"])
    async def dashboard(
        asset: int = Query(default=1861, ge=1),
        timeframe: Literal["M1", "M5", "M15", "M30", "H1"] = "M1",
        expiration: Literal["1m", "2m", "3m", "5m", "10m", "15m"] = "3m",
    ) -> dict:
        # Read-only: derives every value from stored evidence; never contacts the provider.
        conn = open_readonly(settings.database_url)
        try:
            return build_dashboard(conn, asset, timeframe, expiration, int(time.time()),
                                   settings.min_strategy_convergence)
        finally:
            if conn is not None:
                conn.close()

    @app.get("/api/performance", tags=["market"])
    async def performance(
        asset: int = Query(default=1861, ge=1),
        expiration: Literal["1m", "2m", "3m", "5m", "10m", "15m"] = "3m",
    ) -> dict:
        conn = open_readonly(settings.database_url)
        try:
            if conn is None:
                summary_dict = {"decided": 0, "wins": 0, "losses": 0, "ties": 0,
                                "unresolved": 0, "win_rate": None, "interval": None}
            else:
                s = history_summary(conn, asset, expiration_seconds(expiration))
                interval = s.interval()
                summary_dict = {"decided": s.decided, "wins": s.wins, "losses": s.losses,
                                "ties": s.ties, "unresolved": s.unresolved,
                                "win_rate": s.win_rate,
                                "interval": list(interval) if interval else None}
        finally:
            if conn is not None:
                conn.close()
        return {"asset": asset, "expiration": expiration, "strategy": "strategy_1",
                "summary": summary_dict}

    return app


app = create_app()
