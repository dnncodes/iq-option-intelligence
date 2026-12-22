CREATE TABLE shadow_trades (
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
CREATE INDEX shadow_trades_open ON shadow_trades (outcome, asset_id, expiry_s);
