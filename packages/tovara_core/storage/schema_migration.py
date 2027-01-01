"""Idempotent SQLite schema migrations for existing database files."""

from __future__ import annotations

import sqlite3


def migrate_store_config_schema(conn: sqlite3.Connection) -> None:
    """Add bootstrap_claimed to a legacy store_config table when absent."""
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(store_config)")}
    if "bootstrap_claimed" not in columns:
        conn.execute(
            "ALTER TABLE store_config ADD COLUMN bootstrap_claimed "
            "INTEGER NOT NULL DEFAULT 0 CHECK (bootstrap_claimed IN (0, 1))"
        )
        conn.execute(
            "UPDATE store_config SET bootstrap_claimed = 1 "
            "WHERE admin_session_secret_hash IS NOT NULL "
            "AND TRIM(admin_session_secret_hash) <> ''"
        )
