"""The owner's real records can't be wiped by accident, and the sign-in can't be guessed by reloading.

These run on SQLite: an SQLite path in DATABASE_URL takes the same code paths as the online database
(DATABASE_URL set, the owner's records, copy-to-online), without needing a PostgreSQL server.
"""
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from money_agent import config, db
from money_agent.tools import Ledger

TODAY = date(2026, 12, 15)


def test_no_example_money_button_on_the_online_records(tmp_path, monkeypatch):
    """Example money replaces every record, so it must never be offered on the shared online database."""
    monkeypatch.setattr(config, "DATABASE_URL", str(tmp_path / "online.db"))
    Ledger(db.connect(tmp_path / "online.db"), today=lambda: TODAY).add_expense(600, "Shopping", note="Bracelet")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    labels = [b.label for b in at.button]
    assert "Try with example money" not in labels
    assert "Just looking? See it with example money" not in labels
    assert at.session_state.ledger.real_record_count() == 1           # the real record is still there


def test_example_money_still_offered_on_a_local_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert "Try with example money" in [b.label for b in at.button]


def test_wrong_passwords_count_across_page_reloads(tmp_path, monkeypatch):
    """A reload is a new session. The count of wrong passwords must survive it, or the lockout means nothing."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setenv("DATABASE_URL", str(tmp_path / "online.db"))
    monkeypatch.setenv("OWNER_PASSWORD", "long secret phrase")

    def try_password(at, password):
        at.sidebar.text_input[-1].input(password)
        next(b for b in at.sidebar.button if b.label == "Open my records").click().run()

    at = AppTest.from_file("../app.py", default_timeout=30).run()
    for _ in range(5):
        try_password(at, "guess")
    reloaded = AppTest.from_file("../app.py", default_timeout=30).run()   # a fresh page, same server
    try_password(reloaded, "long secret phrase")
    assert not reloaded.exception
    assert any("Too many tries" in e.value for e in reloaded.error)
    assert "owner" not in reloaded.session_state or not reloaded.session_state["owner"]


def test_copy_to_online_refuses_when_only_budgets_are_online(tmp_path, monkeypatch, capsys):
    """Budgets, your own categories and settings (/off, /amharic) count too: copying would delete them."""
    from money_agent.__main__ import main
    Ledger(db.connect(tmp_path / "money.db"), today=lambda: TODAY).add_expense(600, "Shopping")
    Ledger(db.connect(tmp_path / "online.db"), today=lambda: TODAY).set_budget("Transport", 2500)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr("money_agent.__main__.DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DATABASE_URL", str(tmp_path / "online.db"))
    assert main(["copy-to-online"]) == 1
    assert "already has 1 records" in capsys.readouterr().out
    online = Ledger(db.connect(tmp_path / "online.db"), today=lambda: TODAY)
    assert online.check_budgets()["budgets"]                          # the budget is still there


class _FailsOnBudgets:
    """A target database whose connection drops halfway through a copy."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        if sql.startswith("INSERT INTO budgets"):
            raise ConnectionError("connection lost")
        return self._conn.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_a_failed_copy_leaves_the_target_as_it_was(tmp_path):
    source = Ledger(db.connect(tmp_path / "money.db"), today=lambda: TODAY)
    source.add_expense(600, "Shopping")
    source.set_budget("Transport", 2500)
    target = Ledger(db.connect(tmp_path / "online.db"), today=lambda: TODAY)
    target.add_expense(80, "Food & Drinks", note="Coffee")
    with pytest.raises(ConnectionError):
        db.copy_records(source.conn, _FailsOnBudgets(target.conn))
    notes = [e["note"] for e in Ledger(db.connect(tmp_path / "online.db")).list_expenses()["expenses"]]
    assert notes == ["Coffee"]                                        # not emptied, not half-copied
