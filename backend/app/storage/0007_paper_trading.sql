-- Paper-money account. Simulated only: no order is ever sent to a broker, and nothing here
-- touches an IQ Option account. The payout is an assumption, not a verified broker figure.
CREATE TABLE paper_accounts (
    account_id       INTEGER PRIMARY KEY,
    name             TEXT    NOT NULL UNIQUE,
    currency         TEXT    NOT NULL DEFAULT 'PAPER' CHECK (currency = 'PAPER'),
    starting_balance REAL    NOT NULL CHECK (starting_balance > 0),
    payout           REAL    NOT NULL CHECK (payout > 0 AND payout <= 1),
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE TABLE paper_trades (
    trade_id         INTEGER PRIMARY KEY,
    account_id       INTEGER NOT NULL REFERENCES paper_accounts(account_id),
    signal_key       TEXT    NOT NULL UNIQUE,
    family           TEXT    NOT NULL,
    instrument_id    INTEGER NOT NULL,
    direction        TEXT    NOT NULL CHECK (direction IN ('BUY', 'SELL')),
    decision_open    INTEGER NOT NULL,
    expiry_minutes   INTEGER NOT NULL CHECK (expiry_minutes > 0),
    passes_pass_mark INTEGER NOT NULL CHECK (passes_pass_mark IN (0, 1)),
    proposed         INTEGER NOT NULL CHECK (proposed IN (0, 1)),
    stake            REAL    NOT NULL CHECK (stake > 0),
    payout           REAL    NOT NULL CHECK (payout > 0 AND payout <= 1),
    entry_price      REAL    NOT NULL CHECK (entry_price > 0),
    exit_price       REAL    CHECK (exit_price IS NULL OR exit_price > 0),
    status           TEXT    NOT NULL CHECK (status IN ('OPEN', 'SETTLED')),
    outcome          TEXT    CHECK (outcome IN ('WIN', 'LOSS', 'TIE', 'UNRESOLVED')),
    pnl              REAL,
    opened_at        TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    settled_at       TEXT,
    CHECK ((status = 'OPEN' AND outcome IS NULL AND pnl IS NULL AND settled_at IS NULL)
        OR (status = 'SETTLED' AND outcome IS NOT NULL AND pnl IS NOT NULL AND settled_at IS NOT NULL))
);
CREATE INDEX paper_trades_by_status ON paper_trades (account_id, status);
