"""Shared test set-up.

Tests never touch a real database: no online database unless a test sets one up itself.
To also run the ledger tests against PostgreSQL, point MONEY_AGENT_TEST_PG at a throwaway server, e.g.
    MONEY_AGENT_TEST_PG=postgresql://postgres@localhost:55432/postgres pytest
Every test that uses it starts from an empty database. Without it, those tests are skipped.
"""
import os

import pytest

from money_agent import config, db

TEST_PG = os.environ.get("MONEY_AGENT_TEST_PG", "")


@pytest.fixture(autouse=True)
def _no_online_database(monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "OWNER_PASSWORD", "")
    monkeypatch.delenv("DATABASE_URL", raising=False)   # .env is loaded into the environment: hide it
    monkeypatch.delenv("OWNER_PASSWORD", raising=False)


@pytest.fixture
def pg_url():
    if not TEST_PG:
        pytest.skip("set MONEY_AGENT_TEST_PG to run the PostgreSQL tests")
    import psycopg
    with psycopg.connect(TEST_PG, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    return TEST_PG


@pytest.fixture(params=["sqlite", "postgres"])
def any_db(request):
    """A fresh, empty database of each kind: the same test runs on both."""
    if request.param == "sqlite":
        yield db.connect(":memory:")
        return
    conn = db.connect(request.getfixturevalue("pg_url"))
    yield conn
    conn.close()
