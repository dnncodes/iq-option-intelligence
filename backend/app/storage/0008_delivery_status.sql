-- Dead letters: a delivery that exhausted its retries is kept, marked FAILED, with its error.
ALTER TABLE telegram_deliveries ADD COLUMN status TEXT NOT NULL DEFAULT 'SENT'
    CHECK (status IN ('SENT', 'FAILED'));
ALTER TABLE telegram_deliveries ADD COLUMN last_error TEXT;
