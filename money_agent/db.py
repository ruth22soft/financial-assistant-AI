"""Storage: expenses, income, monthly budgets, your own categories, and the agent's long-term memory.

Two kinds of database, same tables and same code:
  - SQLite, one file on your computer (data/money.db). Nothing to set up; used by default and by the tests.
  - PostgreSQL online (for example on Neon), when DATABASE_URL is set. Then the website, the Telegram bot
    and any laptop all read and write the same records.

The rest of the code talks SQLite-style SQL ("?" placeholders, cursor.lastrowid, row["column"]);
PgConnection below translates, so tools.py works with either.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    spent_on   TEXT    NOT NULL,              -- YYYY-MM-DD
    amount     REAL    NOT NULL CHECK (amount > 0),
    category   TEXT    NOT NULL,
    merchant   TEXT,
    note       TEXT,
    source     TEXT    NOT NULL DEFAULT 'chat', -- chat | telegram | receipt | sms | seed
    created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses (spent_on);

-- Money in: salary, business income, transfers received. Never mixed with expenses.
CREATE TABLE IF NOT EXISTS income (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    received_on TEXT    NOT NULL,              -- YYYY-MM-DD
    amount      REAL    NOT NULL CHECK (amount > 0),
    kind        TEXT    NOT NULL,              -- Salary | Business | Money received | Other
    payer       TEXT,
    note        TEXT,
    source      TEXT    NOT NULL DEFAULT 'chat', -- chat | telegram | sms | seed
    created_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_income_date ON income (received_on);

CREATE TABLE IF NOT EXISTS budgets (
    category      TEXT PRIMARY KEY,
    monthly_limit REAL NOT NULL CHECK (monthly_limit > 0)
);

-- Categories the user added in the app, on top of the built-in ones in config.CATEGORIES.
CREATE TABLE IF NOT EXISTS categories (
    name       TEXT PRIMARY KEY COLLATE NOCASE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS memory (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One row per reply: how long it took, how many model calls and tokens, which tools ran.
CREATE TABLE IF NOT EXISTS traces (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at        TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    kind              TEXT    NOT NULL,   -- chat | receipt | sms | daily | weekly
    model             TEXT    NOT NULL,
    steps             INTEGER NOT NULL,   -- model calls in this reply
    seconds           REAL    NOT NULL,
    prompt_tokens     INTEGER,
    completion_tokens INTEGER,
    tools             TEXT    NOT NULL,   -- JSON list of tool names, in order
    outcome           TEXT    NOT NULL    -- answered | blocked | cut_off | too_many_steps | error
);
"""

TABLES = ["expenses", "income", "budgets", "categories", "memory", "traces"]
WITH_IDS = {"expenses", "income", "traces"}  # tables whose rows get a number


def is_online(target: Any) -> bool:
    """True for a PostgreSQL address such as postgresql://user:password@host/db."""
    return str(target).startswith(("postgres://", "postgresql://"))


def connect(target: Path | str, check_same_thread: bool = True):
    """Open (and create the tables if needed) a SQLite file, ":memory:", or a PostgreSQL address.

    The web app passes check_same_thread=False because Streamlit may serve one
    browser session from different threads.
    """
    if is_online(target):
        return PgConnection(str(target))
    if str(target) != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def data_version(conn) -> int:
    """A number that changes when another program (the bot) changes the records. The open page
    compares it every few seconds and redraws when it moves."""
    if isinstance(conn, PgConnection):
        return conn.execute("SELECT n FROM changes WHERE id = 1").fetchone()[0]
    return conn.execute("PRAGMA data_version").fetchone()[0]


# ---------------------------------------------------------------- PostgreSQL
_NOW = "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')"  # same text form as SQLite's

PG_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS expenses (
    id         BIGSERIAL PRIMARY KEY,
    spent_on   TEXT NOT NULL,
    amount     DOUBLE PRECISION NOT NULL CHECK (amount > 0),
    category   TEXT NOT NULL,
    merchant   TEXT,
    note       TEXT,
    source     TEXT NOT NULL DEFAULT 'chat',
    created_at TEXT NOT NULL DEFAULT {_NOW}
);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses (spent_on);
CREATE TABLE IF NOT EXISTS income (
    id          BIGSERIAL PRIMARY KEY,
    received_on TEXT NOT NULL,
    amount      DOUBLE PRECISION NOT NULL CHECK (amount > 0),
    kind        TEXT NOT NULL,
    payer       TEXT,
    note        TEXT,
    source      TEXT NOT NULL DEFAULT 'chat',
    created_at  TEXT NOT NULL DEFAULT {_NOW}
);
CREATE INDEX IF NOT EXISTS idx_income_date ON income (received_on);
CREATE TABLE IF NOT EXISTS budgets (
    category      TEXT PRIMARY KEY,
    monthly_limit DOUBLE PRECISION NOT NULL CHECK (monthly_limit > 0)
);
CREATE TABLE IF NOT EXISTS categories (
    name       TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT {_NOW}
);
CREATE TABLE IF NOT EXISTS memory (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT {_NOW}
);
CREATE TABLE IF NOT EXISTS traces (
    id                BIGSERIAL PRIMARY KEY,
    created_at        TEXT NOT NULL DEFAULT {_NOW},
    kind              TEXT NOT NULL,
    model             TEXT NOT NULL,
    steps             INTEGER NOT NULL,
    seconds           DOUBLE PRECISION NOT NULL,
    prompt_tokens     INTEGER,
    completion_tokens INTEGER,
    tools             TEXT NOT NULL,
    outcome           TEXT NOT NULL
);
-- A counter that goes up whenever the records change, so the open page can redraw (like SQLite's data_version).
CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY, n BIGINT NOT NULL);
INSERT INTO changes (id, n) VALUES (1, 0) ON CONFLICT (id) DO NOTHING;
CREATE OR REPLACE FUNCTION money_changed() RETURNS trigger AS $body$
BEGIN UPDATE changes SET n = n + 1 WHERE id = 1; RETURN NULL; END
$body$ LANGUAGE plpgsql;
""" + "".join(
    f"CREATE OR REPLACE TRIGGER {t}_changed AFTER INSERT OR UPDATE OR DELETE ON {t} "
    f"FOR EACH STATEMENT EXECUTE FUNCTION money_changed();\n"
    for t in ["expenses", "income", "budgets", "categories", "memory"])


class PgRow(tuple):
    """A row that works like sqlite3.Row: row[0], row["amount"] and dict(row)."""

    def __new__(cls, names: list[str], values):
        row = super().__new__(cls, values)
        row._names = names
        return row

    def __getitem__(self, key):
        if isinstance(key, str):
            return super().__getitem__(self._names.index(key))
        return super().__getitem__(key)

    def keys(self) -> list[str]:
        return list(self._names)


def _pg_rows(cursor):
    names = [c.name for c in cursor.description] if cursor.description else []
    return lambda values: PgRow(names, values)


class PgCursor:
    def __init__(self, cursor, lastrowid=None, rows=None):
        self._cursor = cursor
        self.lastrowid = lastrowid
        self.rowcount = cursor.rowcount
        self._rows = rows

    def fetchone(self):
        if self._rows is not None:
            return self._rows[0] if self._rows else None
        return self._cursor.fetchone() if self._cursor.description else None

    def fetchall(self):
        if self._rows is not None:
            return list(self._rows)
        return self._cursor.fetchall() if self._cursor.description else []

    def __iter__(self):
        return iter(self.fetchall())


class PgConnection:
    """A PostgreSQL connection that accepts the SQLite-style SQL the rest of the code uses.

    Each statement is saved straight away (autocommit), like the app's own commit after every change.
    If the connection drops (an online database sleeps when unused), it reconnects and tries once more.
    """

    def __init__(self, url: str):
        import psycopg  # only needed when an online database is used
        self._psycopg = psycopg
        self._url = url
        self._lock = threading.RLock()  # Streamlit may use one session's connection from two threads
        self._conn = None
        self._in_transaction = False
        self._open()
        self.executescript("SELECT pg_advisory_lock(424242);" + PG_SCHEMA + "SELECT pg_advisory_unlock(424242);")

    def _open(self) -> None:
        self._conn = self._psycopg.connect(self._url, autocommit=True, row_factory=_pg_rows,
                                           connect_timeout=15, prepare_threshold=None)

    @staticmethod
    def _translate(sql: str) -> str:
        sql = sql.replace("?", "%s").replace("CURRENT_TIMESTAMP", _NOW)
        return sql.replace("INSERT OR REPLACE INTO", "INSERT INTO")  # only used with a matching ON CONFLICT

    def _run(self, sql: str, params=()):
        for attempt in (1, 2):
            try:
                with self._lock:
                    return self._conn.execute(sql, params or None)
            except self._psycopg.OperationalError:
                # Inside a transaction a retry on a new connection would save half the work: fail instead.
                if attempt == 2 or self._in_transaction or not self._conn.closed:
                    raise
                self._open()  # the connection was closed by the server: open a new one and retry

    def execute(self, sql: str, params=()) -> PgCursor:
        sql = self._translate(sql)
        table = sql.split()[2].lower() if sql.lstrip().upper().startswith("INSERT INTO") else None
        if table in WITH_IDS and "RETURNING" not in sql.upper():
            cursor = self._run(sql + " RETURNING id", params)
            rows = cursor.fetchall()
            return PgCursor(cursor, lastrowid=rows[0][0] if rows else None, rows=[])
        return PgCursor(self._run(sql, params))

    def executescript(self, script: str) -> None:
        with self._lock:
            if self._conn.closed:
                self._open()
            self._conn.execute(script)  # several statements, no parameters

    def commit(self) -> None:
        """Nothing to do: every statement is already saved."""

    @contextmanager
    def transaction(self):
        """Save everything inside together, or nothing if any statement fails (e.g. the connection drops)."""
        with self._lock:
            if self._conn.closed:
                self._open()
            self._in_transaction = True
            try:
                with self._conn.transaction():
                    yield
            finally:
                self._in_transaction = False

    def close(self) -> None:
        self._conn.close()


# ---------------------------------------------------------------- copying and backups
BACKUPS_KEPT = 14  # daily copies; the oldest are removed


def copy_records(source, target) -> dict[str, int]:
    """Copy every table from one database to another (either kind), keeping the row numbers.
    The target's tables are emptied first. All or nothing: if anything fails, the target keeps what it had.
    Returns how many rows each table got."""
    if isinstance(target, PgConnection):
        with target.transaction():
            return _copy_tables(source, target)
    try:
        return _copy_tables(source, target)
    except Exception:
        target.rollback()
        raise


def _copy_tables(source, target) -> dict[str, int]:
    counts = {}
    for table in TABLES:
        rows = source.execute(f"SELECT * FROM {table}").fetchall()
        target.execute(f"DELETE FROM {table}")
        if rows:
            columns = rows[0].keys()
            sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})"
            for row in rows:
                target.execute(sql, tuple(row))
        counts[table] = len(rows)
    if isinstance(target, PgConnection):  # new rows must get numbers after the copied ones
        for table in WITH_IDS:
            target.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                           f"COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)")
    target.commit()
    return counts


def backup(conn, folder: Path | str, name: str) -> Path:
    """Copy the whole database to a SQLite file folder/name. Safe while the app and the bot are using it.
    Works for the online database too, so the laptop keeps its own copy of the online records."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if isinstance(conn, PgConnection):
        copy = connect(target)
        copy_records(conn, copy)
        copy.close()
        return target
    copy = sqlite3.connect(target)
    with copy:
        conn.backup(copy)
    copy.close()
    return target


def daily_backup(conn, folder: Path | str, today: date | None = None, keep: int = BACKUPS_KEPT) -> Path | None:
    """Make today's copy (money-YYYY-MM-DD.db) if there isn't one yet, and keep only the last `keep`."""
    folder = Path(folder)
    name = f"money-{(today or date.today()).isoformat()}.db"
    if (folder / name).exists():
        return None
    made = backup(conn, folder, name)
    daily = sorted(p for p in folder.glob("money-????-??-??.db"))
    for old in daily[:-keep]:
        old.unlink()
    return made


def backup_before(conn, folder: Path | str, what: str) -> Path:
    """A copy taken just before something replaces the records, e.g. money-2026-12-25-153012-before-example.db.
    These are never removed automatically."""
    return backup(conn, folder, f"money-{datetime.now():%Y-%m-%d-%H%M%S}-before-{what}.db")
