"""Typed application configuration loaded from environment variables and .env.

Secrets are wrapped in SecretStr so they never appear in reprs, logs or
serialised responses. Only the backend reads these values.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # .env lives at the repository root, so resolve it from this file, not the cwd.
        env_file=str(Path(__file__).resolve().parents[2] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Provider configuration. The endpoint is a candidate only; see docs/provider-verification.md.
    iq_ws_endpoint: str = Field(default="wss://iqoption.com/echo/websocket")
    iq_api_base: str = Field(default="https://iqoption.com/api/v1")
    iq_ssid: SecretStr | None = None
    iq_email: str | None = None
    iq_password: SecretStr | None = None

    # Live market data stays disabled until a provider adapter is verified and enabled.
    market_data_enabled: bool = False

    # Telegram delivery of validated signals. Off by default: nothing is posted unless
    # TELEGRAM_ENABLED=true. The token and chat id are never logged.
    telegram_enabled: bool = False
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    telegram_expiration: Literal["1m", "2m", "3m", "5m", "10m", "15m"] = "3m"
    # off: log only. validated_only: VALIDATED signals only. guaranteed_15m: VALIDATED at once,
    # plus one ADVISORY (Best Available | Unvalidated) every 14 minutes on a LIVE feed.
    telegram_mode: Literal["off", "validated_only", "guaranteed_15m"] = "validated_only"

    # Paper-money account (simulated; never connected to a broker). The payout is an
    # assumption: no broker payout has been verified, and results are labelled that way.
    paper_start_balance: float = Field(default=10_000.0, gt=0)
    paper_stake_percent: float = Field(default=1.0, gt=0, le=10)
    paper_payout: float = Field(default=0.80, gt=0, le=1)

    # Strategy engine thresholds.
    # Independent correlation groups that must agree (5 groups; engulfing counts once).
    # 4 of 5 is the conservative default: one dissenting group is tolerated, two veto.
    min_strategy_convergence: int = Field(default=4, ge=1, le=7)
    # Active IQ Option ids to record, comma-separated. Only 1861 (EUR/USD) is verified; add an id
    # only after the catalogue confirms it.
    assets: str = Field(default="1861")
    # Policy, not a calibrated value: a one-minute candle needs this many of its 60 seconds.
    # Strict mode is 60. A lower value keeps a short socket gap from resetting warm-up.
    minute_min_coverage_seconds: int = Field(default=50, ge=1, le=60)
    data_buffer_size: int = Field(default=100, ge=10, le=10_000)

    # Infrastructure.
    database_url: str = "sqlite:///./data/iq_intelligence.db"
    redis_url: str | None = None
    app_secret_key: SecretStr | None = None
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    log_level: str = "INFO"

    @field_validator("telegram_chat_id")
    @classmethod
    def _chat_id_format(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"-?[0-9]{1,20}", value.strip()):
            raise ValueError("TELEGRAM_CHAT_ID must be a numeric chat id, e.g. -1001234567890")
        return None if value is None else value.strip()

    @model_validator(mode="after")
    def _telegram_needs_credentials(self) -> Settings:
        missing = self.telegram_bot_token is None or self.telegram_chat_id is None
        if self.telegram_enabled and missing:
            raise ValueError("TELEGRAM_ENABLED=true needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
        return self

    @field_validator("iq_ws_endpoint")
    @classmethod
    def _must_be_wss(cls, value: str) -> str:
        if not value.startswith("wss://"):
            raise ValueError("IQ_WS_ENDPOINT must use wss://")
        return value

    @field_validator("iq_api_base")
    @classmethod
    def _must_be_https(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("IQ_API_BASE must use https://")
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def sqlite_path(database_url: str) -> Path:
    """Filesystem path of a sqlite:/// URL.

    Relative paths resolve against the backend folder, not the process working
    directory, so the API, the recorder and the catalogue sync always open the
    same file no matter where they are started from.
    """
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise ValueError("only sqlite:/// URLs are supported")
    raw = Path(database_url[len(prefix):])
    return raw if raw.is_absolute() else (BACKEND_ROOT / raw).resolve()


def parse_asset_ids(text: str) -> list[int]:
    """Active ids from the ASSETS setting, e.g. "1861,1862". Rejects empty and non-integer input."""
    ids: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise ValueError(f"ASSETS must be comma-separated active ids, got {part!r}")
        ids.append(int(part))
    if not ids:
        raise ValueError("ASSETS must name at least one active id")
    return sorted(set(ids))
