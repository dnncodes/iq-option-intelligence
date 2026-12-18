-- Migration 0001: initial schema.
-- Append-only history. Later migrations add files; existing ones are never edited.

CREATE TABLE instruments (
    instrument_id        INTEGER PRIMARY KEY,
    canonical_symbol     TEXT    NOT NULL,
    display_name         TEXT    NOT NULL,
    category             TEXT    NOT NULL CHECK (category IN ('SPOT','OTC','UNVERIFIED','CLASSIFICATION_CONFLICT')),
    provider             TEXT    NOT NULL,
    provider_identifier  TEXT    NOT NULL,
    classification_source TEXT,
    last_verified_at     TEXT    NOT NULL,
    is_available         INTEGER NOT NULL CHECK (is_available IN (0,1)),
    UNIQUE (provider, provider_identifier),
    CHECK (category NOT IN ('SPOT','OTC') OR classification_source IS NOT NULL)
);

CREATE TABLE candles (
    instrument_id INTEGER NOT NULL REFERENCES instruments(instrument_id),
    timeframe     TEXT    NOT NULL CHECK (timeframe IN ('M1','M5','M15','M30','H1','H4')),
    open_time     TEXT    NOT NULL,
    close_time    TEXT    NOT NULL,
    open          REAL    NOT NULL CHECK (open > 0),
    high          REAL    NOT NULL CHECK (high > 0),
    low           REAL    NOT NULL CHECK (low > 0),
    close         REAL    NOT NULL CHECK (close > 0),
    volume        REAL    CHECK (volume IS NULL OR volume >= 0),
    is_complete   INTEGER NOT NULL CHECK (is_complete IN (0,1)),
    source        TEXT    NOT NULL,
    PRIMARY KEY (instrument_id, timeframe, open_time, source),
    CHECK (low <= min(open, close) AND max(open, close) <= high),
    CHECK (close_time > open_time)
);

CREATE TABLE strategy_results (
    result_id            INTEGER PRIMARY KEY,
    strategy_id          TEXT    NOT NULL CHECK (strategy_id IN ('strategy_1','strategy_2','strategy_3','strategy_4','strategy_5','strategy_6','strategy_7')),
    strategy_version     TEXT    NOT NULL,
    instrument_id        INTEGER NOT NULL REFERENCES instruments(instrument_id),
    timeframe            TEXT    NOT NULL,
    candle_timestamp     TEXT    NOT NULL,
    calculation_timestamp TEXT   NOT NULL,
    direction            TEXT    NOT NULL CHECK (direction IN ('BUY','SELL','NEUTRAL','UNAVAILABLE')),
    validity             INTEGER NOT NULL CHECK (validity IN (0,1)),
    data_quality         TEXT    NOT NULL,
    strategy_score       REAL,
    payload_json         TEXT    NOT NULL,
    CHECK (direction <> 'UNAVAILABLE' OR validity = 0)
);

CREATE TABLE signals (
    signal_id        INTEGER PRIMARY KEY,
    instrument_id    INTEGER NOT NULL REFERENCES instruments(instrument_id),
    timeframe        TEXT    NOT NULL,
    expiration       TEXT    NOT NULL,
    signal_state     TEXT    NOT NULL,
    signal_timestamp TEXT    NOT NULL,
    expires_at       TEXT    NOT NULL,
    data_snapshot_id TEXT    NOT NULL,
    rejection_reasons TEXT   NOT NULL DEFAULT '[]',
    idempotency_key  TEXT    NOT NULL UNIQUE
);

CREATE TABLE audit_log (
    audit_id   INTEGER PRIMARY KEY,
    occurred_at TEXT    NOT NULL,
    event      TEXT    NOT NULL,
    detail_json TEXT   NOT NULL DEFAULT '{}'
);
