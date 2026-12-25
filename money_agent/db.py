"""SQLite storage: expenses, income, monthly budgets, your own categories, and the agent's long-term memory."""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    spent_on   TEXT    NOT NULL,              -- YYYY-MM-DD
    amount     REAL    NOT NULL CHECK (amount > 0),
    category   TEXT    NOT NULL,
    merchant   TEXT,
    note       TEXT,
    source     TEXT    NOT NULL DEFAULT 'chat', -- chat | receipt | sms | seed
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
    source      TEXT    NOT NULL DEFAULT 'chat', -- chat | sms | seed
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
