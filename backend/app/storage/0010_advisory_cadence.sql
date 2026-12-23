-- Tier 2 (ADVISORY) candidates, kept apart from shadow_trades so the official
-- combined_sample count never includes an advisory signal.
CREATE TABLE shadow_advisory (
    shadow_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id      INTEGER NOT NULL,
    direction     TEXT    NOT NULL CHECK (direction IN ('BUY', 'SELL')),
    expiry_s      INTEGER NOT NULL CHECK (expiry_s IN (180, 240, 300)),
    signal_second INTEGER NOT NULL,
    entry_price   REAL,
    settle_price  REAL,
    settle_second INTEGER,
    outcome       TEXT    CHECK (outcome IN ('WIN', 'LOSS', 'TIE', 'UNRESOLVED')),
    groups_json   TEXT    NOT NULL,
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    settled_at    TEXT,
    UNIQUE (asset_id, signal_second, direction, expiry_s)
);
CREATE INDEX shadow_advisory_open ON shadow_advisory (outcome, asset_id, expiry_s);

-- The 15-minute cadence timer. Persisted so a restart never resets it.
CREATE TABLE signal_cadence (
    stream          TEXT    PRIMARY KEY,
    last_emitted_at INTEGER NOT NULL,
    last_tier       TEXT    NOT NULL CHECK (last_tier IN ('VALIDATED', 'ADVISORY', 'START', 'FAILED')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
