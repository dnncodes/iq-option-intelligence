"""The dashboard contract for payouts, provider classification and the Strategy 2 wording."""

from __future__ import annotations

import sqlite3

import pytest

from app.config import get_settings
from app.dashboard import STRATEGY_NAMES, classification_block, payout_block
from app.storage.bars import SecondBarRepository

ASSET = 1861


def db(tmp_path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(tmp_path / "c.db"), isolation_level=None)
    SecondBarRepository(conn)
    conn.execute("INSERT INTO instruments (instrument_id, canonical_symbol, display_name, category,"
                 " provider, provider_identifier, classification_source, last_verified_at,"
                 " is_available) VALUES (?, 'EURUSD-op', 'EUR/USD', 'UNVERIFIED', 'iq-option', '1861', NULL, "
                 "'2026-12-22T00:00:00+00:00', 1)",
                 (ASSET,))
    conn.execute("INSERT INTO catalogue_detail (instrument_id, catalogue_name, section, enabled,"
                 " is_suspended, name_hint, synced_at) VALUES (?, 'EUR/USD', 'binary', 1, 0, 'NO_OTC_IN_NAME',"
                 " '2026-12-22T00:00:00+00:00')", (ASSET,))
    return conn


def test_payout_is_the_config_assumption_and_never_claims_verification():
    p = payout_block(ASSET)
    assert p["source"] == "config_fallback"
    assert p["verified"] is False
    assert p["value"] == get_settings().paper_payout
    assert p["breakeven"] == pytest.approx(1 / (1 + p["value"]))


def test_classification_reports_provider_fields_and_keeps_category_unverified(tmp_path):
    conn = db(tmp_path)
    c = classification_block(conn, ASSET)
    assert c["provider"] == "iq-option"
    assert c["section"] == "binary"
    assert c["category"] == "UNVERIFIED"
    assert "not verified" in c["category_reason"]
    assert c["availability"] == "AVAILABLE"
    conn.close()


def test_suspended_asset_is_reported_as_suspended(tmp_path):
    conn = db(tmp_path)
    conn.execute("UPDATE catalogue_detail SET is_suspended = 1 WHERE instrument_id = ?", (ASSET,))
    assert classification_block(conn, ASSET)["availability"] == "SUSPENDED"
    conn.close()


def test_unknown_asset_gives_the_exact_reason(tmp_path):
    conn = db(tmp_path)
    c = classification_block(conn, 999)
    assert c["provider"] is None
    assert c["category_reason"] == "asset not found in the catalogue"
    conn.close()


def test_strategy_2_canonical_name():
    assert STRATEGY_NAMES["strategy_2"] == "FIBO REI DAS BINARIAS (HTF Fibonacci levels)"


def test_strategy_2_warmup_reason_is_canonical():
    from datetime import UTC, datetime, timedelta

    from app.contracts.models import Candle
    from app.strategies.fibo_levels import fibo_view

    start = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    minutes = [Candle(instrument_id=ASSET, timeframe="M1", open_time=start + timedelta(minutes=i),
                      close_time=start + timedelta(minutes=i + 1), open=1.1, high=1.1002,
                      low=1.0998, close=1.1001, volume=None, is_complete=True, source="test")
               for i in range(3)]
    view = fibo_view(minutes, [])
    assert view.status == "INSUFFICIENT_DATA"
    assert view.reason == "Live: warming up \u2014 needs 1 complete UTC day of anchor data"
    for banned in ("proposed", "averages", "EMA"):
        assert banned not in view.reason
