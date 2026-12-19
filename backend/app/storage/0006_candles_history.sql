-- Migration 0006: historical candles fetched on request (get-candles v2).
-- Kept apart from second_bars (live, one-second) so the source and the provenance of
-- every row are explicit. One row per active, candle size and open time (epoch seconds).
-- Re-fetching the same window is idempotent: duplicates are ignored, never overwritten.

CREATE TABLE candles_history (
    instrument_id INTEGER NOT NULL,
    size          INTEGER NOT NULL CHECK (size > 0),
    from_ts       INTEGER NOT NULL,
    open          REAL    NOT NULL CHECK (open > 0),
    high          REAL    NOT NULL CHECK (high > 0),
    low           REAL    NOT NULL CHECK (low > 0),
    close         REAL    NOT NULL CHECK (close > 0),
    volume        REAL    CHECK (volume IS NULL OR volume >= 0),
    source        TEXT    NOT NULL,
    fetched_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (instrument_id, size, from_ts),
    CHECK (low <= min(open, close) AND max(open, close) <= high)
);
