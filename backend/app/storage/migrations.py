"""Forward-only SQLite migration runner.

Each migration is a numbered .sql file in this package. A migration is applied
once, inside a transaction, and its name is recorded in schema_migrations.
"""

from __future__ import annotations

import sqlite3
from importlib import resources
from pathlib import Path

_TRACKING_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    name       TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
)
"""


def _migration_files() -> list[tuple[str, str]]:
    package = resources.files("app.storage")
    found = [
        (entry.name, entry.read_text(encoding="utf-8"))
        for entry in package.iterdir()
        if entry.name.endswith(".sql")
    ]
    return sorted(found)


def apply_migrations(connection: sqlite3.Connection) -> list[str]:
    """Apply pending migrations and return the names that were applied."""
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(_TRACKING_TABLE)
    done = {row[0] for row in connection.execute("SELECT name FROM schema_migrations")}
    applied: list[str] = []
    for name, sql in _migration_files():
        if name in done:
            continue
        connection.execute("BEGIN")
        try:
            _run_script(connection, sql)
            connection.execute("INSERT INTO schema_migrations (name) VALUES (?)", (name,))
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        applied.append(name)
    return applied


def _run_script(connection: sqlite3.Connection, sql: str) -> None:
    # Drop comment lines first, then split on ';'. Our migrations contain no
    # string literals with ';', so this split is safe for them.
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    for statement in (part.strip() for part in code.split(";")):
        if statement:
            connection.execute(statement)


def connect(path: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.row_factory = sqlite3.Row
    return connection
