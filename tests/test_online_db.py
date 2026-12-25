"""The online database (PostgreSQL): same records and behaviour as the local file.

Runs only when MONEY_AGENT_TEST_PG points at a throwaway PostgreSQL server (see conftest.py).
"""
from datetime import date

import pytest

from money_agent import db
from money_agent.seed import seed
from money_agent.tools import Ledger

TODAY = date(2026, 12, 25)


def test_income_cash_flow_and_loan_income_online(pg_url):
    ledger = Ledger(db.connect(pg_url), today=lambda: TODAY)
    out = ledger.add_income(35000, "Salary", payer="Employer")
    assert isinstance(out["saved_income_id"], int)
    ledger.add_expense(1200, "Groceries")
    flow = ledger.get_cash_flow("this_month")
    assert (flow["money_in"], flow["money_out"], flow["left"]) == (35000, 1200, 33800)
    assert ledger.regular_monthly_income()[0] == 35000


def test_two_programs_see_each_others_changes(pg_url):
    """The website and the bot are two connections to the same online database."""
    web = Ledger(db.connect(pg_url), today=lambda: TODAY)
    bot = Ledger(db.connect(pg_url), today=lambda: TODAY)
    before = web.data_version()
    bot.channel = "telegram"
    bot.add_expense(300, "Transport")
    assert web.data_version() != before                       # the page knows to redraw
    assert web.list_expenses()["expenses"][0]["source"] == "telegram"
    web.add_category("Church & Charity")
    assert "Church & Charity" in bot.categories()             # the same categories everywhere
    v = web.data_version()
    web.list_expenses()
    assert web.data_version() == v                            # reading changes nothing


def test_seed_and_example_money_online(pg_url):
    ledger = Ledger(db.connect(pg_url), today=lambda: TODAY)
    assert seed(ledger) > 0
    assert seed(ledger, reset=True) > 0                       # budgets upsert, no duplicate errors
    assert ledger.real_record_count() == 0 and ledger.check_budgets()["budgets"]


def test_copy_local_records_online_and_back(pg_url, tmp_path):
    local = Ledger(db.connect(tmp_path / "money.db"), today=lambda: TODAY)
    seed(local)
    local.add_expense(600, "Shopping", note="Bracelet")
    local.add_category("Car")
    local.remember("preference:language", "Amharic")
    online_conn = db.connect(pg_url)
    counts = db.copy_records(local.conn, online_conn)
    assert counts["expenses"] == len(local.conn.execute("SELECT id FROM expenses").fetchall())
    online = Ledger(online_conn, today=lambda: TODAY)
    last_local = local.list_expenses(1)["expenses"][0]
    assert online.list_expenses(1)["expenses"][0] == last_local      # same rows, same numbers
    assert online.own_categories() == ["Car"] and online.memories()["preference:language"] == "Amharic"
    new = online.add_expense(50, "Transport")["saved_expense_id"]
    assert new == last_local["id"] + 1                               # numbering carries on after the copy
    # and the laptop's daily backup of the online records is a normal SQLite file
    copy = db.backup(online_conn, tmp_path / "backups", "money-copy.db")
    assert Ledger(db.connect(copy)).list_expenses(1)["expenses"][0]["id"] == new


def test_reconnects_after_the_server_drops_the_connection(pg_url):
    """Neon closes connections when the database sleeps; the next question must still work."""
    import psycopg
    conn = db.connect(pg_url)
    ledger = Ledger(conn, today=lambda: TODAY)
    ledger.add_expense(100, "Transport")
    pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
    with psycopg.connect(pg_url, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    assert ledger.get_spending("today")["total"] == 100


def test_connecting_twice_at_once_is_safe(pg_url):
    a, b = db.connect(pg_url), db.connect(pg_url)   # the tables and triggers exist once
    assert a.execute("SELECT COUNT(*) FROM changes").fetchone()[0] == 1
    b.close(), a.close()


def test_website_visitors_get_examples_and_the_owner_gets_the_online_records(pg_url, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from money_agent import config
    Ledger(db.connect(pg_url)).add_expense(600, "Shopping", note="Bracelet")   # the owner's real record
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setattr(config, "DATABASE_URL", pg_url)
    monkeypatch.setattr(config, "OWNER_PASSWORD", "long secret phrase")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert not isinstance(at.session_state.ledger.conn, db.PgConnection)     # a visitor: example money
    assert at.session_state.ledger.real_record_count() == 0

    password = lambda: next(t for t in at.sidebar.text_input if t.label == "Password")
    open_button = lambda: next(b for b in at.sidebar.button if b.label == "Open my records")
    password().set_value("wrong")
    open_button().click().run()
    assert any("isn't right" in e.value for e in at.sidebar.error)
    assert not at.session_state.get("owner")

    password().set_value("long secret phrase")
    open_button().click().run()
    assert not at.exception
    assert isinstance(at.session_state.ledger.conn, db.PgConnection)         # the owner: the online database
    assert at.session_state.ledger.list_expenses(1)["expenses"][0]["note"] == "Bracelet"
    assert not any("example money" in i.value for i in at.info)              # no demo banner for the owner

    next(b for b in at.sidebar.button if b.label == "Sign out").click().run()
    assert not isinstance(at.session_state.ledger.conn, db.PgConnection)


def test_copy_to_online_command(pg_url, tmp_path, monkeypatch, capsys):
    from money_agent import config
    from money_agent.__main__ import main
    local = Ledger(db.connect(tmp_path / "money.db"), today=lambda: TODAY)
    local.add_expense(600, "Shopping", note="Bracelet")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr("money_agent.__main__.DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DATABASE_URL", pg_url)
    assert main(["copy-to-online"]) == 0
    assert "1 expenses" in capsys.readouterr().out
    assert main(["copy-to-online"]) == 1                        # refuses to overwrite without --force
    assert main(["copy-to-online", "--force"]) == 0
    assert list((tmp_path / "backups").glob("*-before-copy-to-online.db"))
    assert Ledger(db.connect(pg_url)).list_expenses()["expenses"][0]["note"] == "Bracelet"


def test_whole_page_on_the_online_database(pg_url, tmp_path, monkeypatch):
    """The laptop with DATABASE_URL set: every tab, the forms and a chat, all on PostgreSQL."""
    from streamlit.testing.v1 import AppTest
    from money_agent import agent as agent_module, config
    from test_agent_loop import FakeClient, call, completion
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DATABASE_URL", pg_url)
    monkeypatch.setattr(config, "api_key", lambda: "test-key")
    fake = FakeClient([completion(tool_calls=[call("c1", "add_expense", {"amount": 200, "category": "Transport"})]),
                       completion(content="Saved 200 birr under Transport.")])
    monkeypatch.setattr(agent_module, "make_client", lambda key=None: fake)
    seed(Ledger(db.connect(pg_url)))
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert isinstance(at.session_state.ledger.conn, db.PgConnection)
    for i in range(len(at.tabs)):
        assert not at.exception, i
    next(s for s in at.selectbox if s.label == "Category").set_value("Education")
    next(n for n in at.number_input if n.label == "Monthly limit (birr)").set_value(2500)
    next(b for b in at.button if b.label == "Save budget").click().run()
    next(t for t in at.text_input if t.label == "New category").set_value("Church & Charity")
    next(b for b in at.button if b.label == "Add").click().run()
    at.chat_input[0].set_value("Paid 200 for a taxi").run()
    assert not at.exception
    online = Ledger(db.connect(pg_url))
    assert {b["category"]: b["monthly_limit"] for b in online.check_budgets()["budgets"]}["Education"] == 2500
    assert online.own_categories() == ["Church & Charity"]
    assert online.list_expenses(1)["expenses"][0]["amount"] == 200
    assert online.real_record_count() == 1
