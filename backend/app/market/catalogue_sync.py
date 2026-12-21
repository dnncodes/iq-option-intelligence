"""Catalogue sync: store every provider symbol, with its state, in the platform database.

Each catalogue entry becomes an `instruments` row (provider 'iq-option', id = active id)
with category UNVERIFIED, plus a `catalogue_detail` row with the provider's own fields.
The name is kept as a hint only; no category is assigned from it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.config import sqlite_path
from app.market.iq_adapter import CatalogueEntry

PROVIDER = "iq-option"
CANONICAL_MAX = 32
NAME_PREFIX = "front."


@dataclass(frozen=True)
class CatalogueRow:
    instrument_id: int
    canonical_symbol: str
    display_name: str
    section: str
    enabled: bool
    is_suspended: bool
    name_hint: str

    @property
    def is_available(self) -> bool:
        return self.enabled and not self.is_suspended


def canonical_symbol(name: str) -> str:
    """Provider name without its 'front.' prefix. Kept as the provider wrote it."""
    return name[len(NAME_PREFIX):] if name.startswith(NAME_PREFIX) else name


def name_hint(name: str) -> str:
    return "OTC_IN_NAME" if "OTC" in name.upper() else "NO_OTC_IN_NAME"


def rows_from(entries: Iterable[CatalogueEntry]) -> list[CatalogueRow]:
    rows: list[CatalogueRow] = []
    for e in entries:
        canonical = canonical_symbol(e.name)
        if not canonical or len(canonical) > CANONICAL_MAX:
            continue  # the platform contract bounds the symbol length; such rows are skipped
        rows.append(CatalogueRow(
            instrument_id=e.active_id,
            canonical_symbol=canonical,
            display_name=e.name,
            section=e.section,
            enabled=e.enabled,
            is_suspended=e.is_suspended,
            name_hint=name_hint(e.name),
        ))
    return rows


def persist(conn: sqlite3.Connection, rows: Iterable[CatalogueRow],
            now: datetime | None = None) -> int:
    stamp = (now or datetime.now(UTC)).isoformat()
    count = 0
    conn.execute("BEGIN")
    try:
        for r in rows:
            conn.execute(
                """
                INSERT INTO instruments (instrument_id, canonical_symbol, display_name,
                    category, provider, provider_identifier, classification_source,
                    last_verified_at, is_available)
                VALUES (?, ?, ?, 'UNVERIFIED', ?, ?, NULL, ?, ?)
                ON CONFLICT (instrument_id) DO UPDATE SET
                    canonical_symbol = excluded.canonical_symbol,
                    display_name = excluded.display_name,
                    last_verified_at = excluded.last_verified_at,
                    is_available = excluded.is_available
                """,
                (r.instrument_id, r.canonical_symbol, r.display_name, PROVIDER,
                 str(r.instrument_id), stamp, int(r.is_available)),
            )
            conn.execute(
                """
                INSERT INTO catalogue_detail (instrument_id, catalogue_name, section, enabled,
                    is_suspended, name_hint, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (instrument_id) DO UPDATE SET
                    catalogue_name = excluded.catalogue_name,
                    section = excluded.section,
                    enabled = excluded.enabled,
                    is_suspended = excluded.is_suspended,
                    name_hint = excluded.name_hint,
                    synced_at = excluded.synced_at
                """,
                (r.instrument_id, r.display_name, r.section, int(r.enabled),
                 int(r.is_suspended), r.name_hint, stamp),
            )
            count += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return count


def list_instruments(conn: sqlite3.Connection) -> list[dict]:
    """Catalogue with each symbol's latest scan, for the API. Read-only."""
    rows = conn.execute(
        """
        SELECT i.instrument_id, i.canonical_symbol, i.display_name, i.category,
               d.section, d.enabled, d.is_suspended, d.name_hint,
               (SELECT s.status FROM candle_scans s WHERE s.instrument_id = i.instrument_id
                ORDER BY s.scanned_at DESC, s.scan_id DESC LIMIT 1) AS last_status,
               (SELECT s.frames FROM candle_scans s WHERE s.instrument_id = i.instrument_id
                ORDER BY s.scanned_at DESC, s.scan_id DESC LIMIT 1) AS last_frames,
               (SELECT s.scanned_at FROM candle_scans s WHERE s.instrument_id = i.instrument_id
                ORDER BY s.scanned_at DESC, s.scan_id DESC LIMIT 1) AS last_scanned_at,
               (SELECT s.distinct_closes FROM candle_scans s
                WHERE s.instrument_id = i.instrument_id
                ORDER BY s.scanned_at DESC, s.scan_id DESC LIMIT 1) AS last_distinct_closes
        FROM instruments i
        LEFT JOIN catalogue_detail d ON d.instrument_id = i.instrument_id
        WHERE i.provider = ?
        ORDER BY i.instrument_id
        """,
        (PROVIDER,),
    ).fetchall()
    keys = ("instrument_id", "canonical_symbol", "display_name", "category", "section",
            "enabled", "is_suspended", "name_hint", "last_status", "last_frames",
            "last_scanned_at", "last_distinct_closes")
    return [dict(zip(keys, r, strict=True)) for r in rows]


def read_instruments(database_url: str) -> list[dict]:
    """Read-only view for the API. A missing database or table gives an empty list."""
    try:
        path = sqlite_path(database_url)  # resolves relative URLs against backend/, not the cwd
    except ValueError:
        return []
    try:
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    except sqlite3.OperationalError:
        return []
    try:
        return list_instruments(conn)
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()
