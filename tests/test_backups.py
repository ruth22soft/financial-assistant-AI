"""Your records are protected: daily copies, a copy before example money replaces them, and labels."""
import sqlite3
from datetime import date

from money_agent import db
from money_agent.seed import seed
from money_agent.tools import Ledger


def _count(path):
    return sqlite3.connect(path).execute("SELECT COUNT(*) FROM expenses").fetchone()[0]


def test_daily_backup_once_a_day_and_only_the_last_ones_kept(tmp_path):
    ledger = Ledger(db.connect(tmp_path / "money.db"), today=lambda: date(2026, 12, 25))
    ledger.add_expense(300, "Transport")
    folder = tmp_path / "backups"
    first = db.daily_backup(ledger.conn, folder, date(2026, 12, 25))
    assert first.name == "money-2026-12-25.db" and _count(first) == 1
    assert db.daily_backup(ledger.conn, folder, date(2026, 12, 25)) is None   # already done today
    for day in range(1, 20):
        db.daily_backup(ledger.conn, folder, date(2027, 1, day), keep=3)
    names = sorted(p.name for p in folder.glob("money-*.db"))
    assert names == ["money-2027-01-17.db", "money-2027-01-18.db", "money-2027-01-19.db"]


def test_copy_before_replacing_is_kept(tmp_path):
    ledger = Ledger(db.connect(tmp_path / "money.db"))
    ledger.add_expense(600, "Shopping", note="Bracelet")
    copy = db.backup_before(ledger.conn, tmp_path / "backups", "example")
    assert copy.name.endswith("-before-example.db") and _count(copy) == 1
    db.daily_backup(ledger.conn, tmp_path / "backups", keep=1)
    assert copy.exists()  # pruning only touches the daily copies


def test_real_records_are_counted_apart_from_example_money():
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 12, 25))
    seed(ledger)
    assert ledger.real_record_count() == 0
    ledger.add_expense(300, "Transport")
    ledger.add_income(20000, "Salary")
    assert ledger.real_record_count() == 2


def test_entries_typed_to_the_bot_are_labelled_telegram():
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 12, 25))
    ledger.channel = "telegram"
    ledger.add_expense(300, "Transport")                       # typed in the Telegram chat
    ledger.add_expense(350, "Food & Drinks", source="receipt")  # a photo stays a receipt
    ledger.add_income(1000, "Money received", source="sms")    # a forwarded SMS stays an SMS
    ledger.add_income(500, "Other")
    sources = [r[0] for r in ledger.conn.execute("SELECT source FROM expenses UNION ALL SELECT source FROM income")]
    assert sources == ["telegram", "receipt", "sms", "telegram"]
