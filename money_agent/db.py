"""SQLite storage: expenses, income, monthly budgets, your own categories, and the agent's long-term memory."""
import sqlite3
from datetime import date, datetime
from pathlib import Path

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


def connect(path: Path | str, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open (and create if needed) the database. Use ":memory:" for tests.

    The web app passes check_same_thread=False because Streamlit may serve one
    browser session from different threads.
    """
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


# ---------------------------------------------------------------- backups
BACKUPS_KEPT = 14  # daily copies; the oldest are removed


def backup(conn: sqlite3.Connection, folder: Path | str, name: str) -> Path:
    """Copy the whole database to folder/name. Safe while the app and the bot are using it."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    copy = sqlite3.connect(target)
    with copy:
        conn.backup(copy)
    copy.close()
    return target


def daily_backup(conn: sqlite3.Connection, folder: Path | str, today: date | None = None,
                 keep: int = BACKUPS_KEPT) -> Path | None:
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


def backup_before(conn: sqlite3.Connection, folder: Path | str, what: str) -> Path:
    """A copy taken just before something replaces the records, e.g. money-2026-12-25-153012-before-example.db.
    These are never removed automatically."""
    return backup(conn, folder, f"money-{datetime.now():%Y-%m-%d-%H%M%S}-before-{what}.db")
