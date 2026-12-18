-- Migration 0004: price-movement evidence for each scan.
-- A symbol can deliver candle frames while its price never changes (flat or stale).
-- distinct_closes counts the different close prices seen in the window.
ALTER TABLE candle_scans ADD COLUMN distinct_closes INTEGER NOT NULL DEFAULT 0 CHECK (distinct_closes >= 0);
