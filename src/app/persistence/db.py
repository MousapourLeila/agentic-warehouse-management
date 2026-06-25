from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator, Sequence

from app.config import get_db_path


def _uses_postgres() -> bool:
    return bool(os.getenv("DATABASE_URL"))


class CompatCursor:
    """Normalises SQLite (?) and PostgreSQL (%s) placeholders and row access."""

    def __init__(self, cursor: Any, *, is_postgres: bool) -> None:
        self._cursor = cursor
        self._is_postgres = is_postgres
        self._lastrowid: int | None = None

    @property
    def lastrowid(self) -> int | None:
        return self._lastrowid

    def _adapt_sql(self, sql: str) -> str:
        if self._is_postgres:
            return sql.replace("?", "%s")
        return sql

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> "CompatCursor":
        adapted = self._adapt_sql(sql)
        self._cursor.execute(adapted, params or ())
        if adapted.strip().upper().startswith("INSERT"):
            if self._is_postgres:
                self._cursor.execute("SELECT LASTVAL()")
                row = self._cursor.fetchone()
                if row is not None:
                    self._lastrowid = int(
                        row[0] if isinstance(row, tuple) else row["lastval"]
                    )
            else:
                self._lastrowid = self._cursor.lastrowid
        return self

    def fetchone(self) -> Any:
        return self._cursor.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cursor.fetchall()

    def executemany(self, sql: str, params_seq: Sequence[Sequence[Any]]) -> None:
        adapted = self._adapt_sql(sql)
        self._cursor.executemany(adapted, params_seq)


class CompatConnection:
    def __init__(self, conn: Any, *, is_postgres: bool) -> None:
        self._conn = conn
        self._is_postgres = is_postgres

    def cursor(self) -> CompatCursor:
        return CompatCursor(self._conn.cursor(), is_postgres=self._is_postgres)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()


def _connect_sqlite() -> CompatConnection:
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return CompatConnection(conn, is_postgres=False)


def _connect_postgres() -> CompatConnection:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "psycopg is required for PostgreSQL. Install with: pip install -e '.[gcp]'"
        ) from exc

    raw = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
    return CompatConnection(raw, is_postgres=True)


@contextmanager
def get_connection() -> Iterator[CompatConnection]:
    conn = _connect_postgres() if _uses_postgres() else _connect_sqlite()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if _uses_postgres():
            conn._conn.close()  # noqa: SLF001
        else:
            conn._conn.close()  # noqa: SLF001


def database_backend() -> str:
    return "postgresql" if _uses_postgres() else "sqlite"
