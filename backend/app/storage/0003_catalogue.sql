-- Migration 0003: provider catalogue detail and candle-availability scans.
-- Catalogue symbols are rows in `instruments` (provider 'iq-option', id = active id).
-- Category is UNVERIFIED for all of them: a name suffix such as "-OTC" is a hint
-- only, and the platform never treats a hint as classification evidence.

CREATE TABLE catalogue_detail (
    instrument_id   INTEGER PRIMARY KEY REFERENCES instruments(instrument_id),
    catalogue_name  TEXT    NOT NULL,
    section         TEXT    NOT NULL CHECK (section IN ('binary','turbo','blitz')),
    enabled         INTEGER NOT NULL CHECK (enabled IN (0,1)),
    is_suspended    INTEGER NOT NULL CHECK (is_suspended IN (0,1)),
    name_hint       TEXT    NOT NULL CHECK (name_hint IN ('OTC_IN_NAME','NO_OTC_IN_NAME')),
    synced_at       TEXT    NOT NULL
);

CREATE TABLE candle_scans (
    scan_id        INTEGER PRIMARY KEY,
    instrument_id  INTEGER NOT NULL REFERENCES instruments(instrument_id),
    scanned_at     TEXT    NOT NULL,
    window_seconds INTEGER NOT NULL CHECK (window_seconds > 0),
    frames         INTEGER NOT NULL CHECK (frames >= 0),
    status         TEXT    NOT NULL CHECK (status IN ('LIVE','SILENT','ERROR')),
    detail         TEXT
);

CREATE INDEX candle_scans_latest ON candle_scans (instrument_id, scanned_at);
