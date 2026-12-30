"""SQLite WAL connection initialization and transaction helpers."""

from __future__ import annotations

import itertools
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

_SAVEPOINT_SEQUENCE = itertools.count(1)


def open_sqlite(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite connection configured for WAL mode and concurrent readers."""
    resolved_path = Path(db_path)
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(resolved_path),
        isolation_level=None,
        check_same_thread=False,
        timeout=5.0,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def immediate_transaction(conn: sqlite3.Connection) -> Generator[sqlite3.Connection]:
    """Run a block inside an immediate transaction, re-entrant via savepoints."""
    if conn.in_transaction:
        savepoint = f"tovara_sp_{next(_SAVEPOINT_SEQUENCE)}"
        conn.execute(f"SAVEPOINT {savepoint}")
        try:
            yield conn
        except BaseException:
            conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
            raise
        else:
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    else:
        if conn.in_transaction:
            conn.execute("COMMIT")
