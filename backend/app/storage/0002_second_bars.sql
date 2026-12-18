-- Migration 0002: one-second bars from the live candle stream.
-- instrument_id here is the IQ Option active id (for example 1861 for EUR/USD).
-- One row per active and second. Repeated frames for the same second are upserted,
-- so the latest update is kept.

CREATE TABLE second_bars (
    instrument_id INTEGER NOT NULL,
    second        INTEGER NOT NULL,
    open          REAL    NOT NULL CHECK (open > 0),
    high          REAL    NOT NULL CHECK (high > 0),
    low           REAL    NOT NULL CHECK (low > 0),
    close         REAL    NOT NULL CHECK (close > 0),
    volume        REAL    CHECK (volume IS NULL OR volume >= 0),
    phase         TEXT,
    received_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (instrument_id, second),
    CHECK (low <= min(open, close) AND max(open, close) <= high)
);

CREATE INDEX second_bars_by_time ON second_bars (second);
