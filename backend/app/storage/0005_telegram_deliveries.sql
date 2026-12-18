-- Delivery log for Telegram posts. One row per message sent. The key is unique, so a
-- restart can never post the same signal or result twice.
CREATE TABLE telegram_deliveries (
    delivery_key        TEXT    PRIMARY KEY,
    kind                TEXT    NOT NULL CHECK (kind IN ('SIGNAL', 'RESULT')),
    instrument_id       INTEGER NOT NULL,
    strategy_id         TEXT    NOT NULL,
    signal_second       INTEGER NOT NULL,
    expiry_seconds      INTEGER NOT NULL CHECK (expiry_seconds > 0),
    direction           TEXT    NOT NULL CHECK (direction IN ('BUY', 'SELL')),
    outcome             TEXT    CHECK (outcome IN ('WIN', 'LOSS', 'TIE', 'UNRESOLVED')),
    telegram_message_id INTEGER,
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX telegram_deliveries_signal ON telegram_deliveries (kind, instrument_id, strategy_id, signal_second, expiry_seconds);
