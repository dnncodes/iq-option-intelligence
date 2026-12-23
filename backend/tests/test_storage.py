import sqlite3

import pytest

from app.storage.migrations import apply_migrations, connect


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "test.db")
    yield connection
    connection.close()


def _tables(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {row[0] for row in rows}


def test_migrations_create_all_tables(conn):
    applied = apply_migrations(conn)
    assert set(applied) == {"schema.sql", "0002_second_bars.sql", "0003_catalogue.sql",
                            "0004_scan_quality.sql", "0005_telegram_deliveries.sql",
                            "0006_candles_history.sql",
                            "0007_paper_trading.sql", "0008_delivery_status.sql",
                            "0009_shadow_trades.sql", "0010_advisory_cadence.sql"}
    assert {"instruments", "candles", "strategy_results", "signals", "audit_log",
            "candles_history"} <= _tables(conn)


def test_migrations_are_idempotent(conn):
    apply_migrations(conn)
    assert apply_migrations(conn) == []


def test_candle_check_constraint_rejects_bad_ohlc(conn):
    apply_migrations(conn)
    conn.execute(
        "INSERT INTO instruments VALUES (1,'EURUSD','EUR/USD','SPOT','t','1','src','2026-01-01T00:00:00Z',1)"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO candles VALUES (1,'M1','2026-01-01T00:00:00Z','2026-01-01T00:01:00Z',"
            "1.10,1.05,1.09,1.11,NULL,1,'t')"
        )


def test_spot_without_source_rejected(conn):
    apply_migrations(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO instruments VALUES (1,'EURUSD','EUR/USD','SPOT','t','1',NULL,'2026-01-01T00:00:00Z',1)"
        )


def test_unavailable_direction_cannot_be_valid(conn):
    apply_migrations(conn)
    conn.execute(
        "INSERT INTO instruments VALUES (1,'EURUSD','EUR/USD','UNVERIFIED','t','1',NULL,'2026-01-01T00:00:00Z',1)"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO strategy_results (strategy_id,strategy_version,instrument_id,timeframe,"
            "candle_timestamp,calculation_timestamp,direction,validity,data_quality,payload_json) "
            "VALUES ('strategy_1','1',1,'M1','2026-01-01T00:00:00Z','2026-01-01T00:00:01Z',"
            "'UNAVAILABLE',1,'HEALTHY','{}')"
        )
