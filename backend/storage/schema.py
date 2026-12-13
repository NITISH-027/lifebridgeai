"""SQLite connection factory, pragmas, and schema initialization."""

from __future__ import annotations

import sqlite3

from . import sql


def connect_sqlite(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection configured with row factory, busy timeout, and foreign keys."""
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(sql.PRAGMA_BUSY_TIMEOUT)
    conn.execute(sql.PRAGMA_FOREIGN_KEYS)
    return conn


def init_schema(db_path: str) -> None:
    """Initialize WAL mode and create all required tables and indexes."""
    with connect_sqlite(db_path) as conn:
        conn.execute(sql.PRAGMA_WAL_MODE)
        conn.executescript(sql.DDL_SCHEMA)
