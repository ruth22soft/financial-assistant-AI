"""Smoke test for the web app: it loads, sample data fills the dashboard. No AI calls are made."""
from streamlit.testing.v1 import AppTest

import json
from types import SimpleNamespace as NS

from money_agent import agent as agent_module
from money_agent import config


def test_app_loads_and_shows_sample_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")  # never touch the real database

    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert any("Let's get started" in m.value for m in at.markdown)  # the getting-started card first
    assert at.button(key="example_from_start").label.startswith("Just looking?")

    next(b for b in at.sidebar.button if b.label == "Try with example money").click().run()
    assert not at.exception
    assert at.session_state.ledger.check_budgets()["budgets"], "budgets should be loaded"
    assert len(at.dataframe) == 2  # recent expenses, and money in this month (the sample salary)


def test_demo_mode_gives_each_visitor_sample_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setattr(config, "DEMO_MAX_AI_REQUESTS", 0)
    monkeypatch.setattr(config, "api_key", lambda: "test-key")

    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert at.session_state.ledger.get_spending("this_month")["total"] > 0  # pre-filled
    assert not (tmp_path / "money.db").exists()  # nothing written to disk

    at.chat_input[0].set_value("Paid 200 for a taxi").run()  # limit is 0, so no AI call is made
    assert "used all the free questions" in at.session_state.chat[-1]["text"]


class _FakeClient:
    """Stands in for the AI service and records which key it was created with."""
    keys = []

    def __init__(self, key):
        _FakeClient.keys.append(key)
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        msg = NS(content="Saved.", tool_calls=None,
                 model_dump=lambda exclude_none=True: {"role": "assistant", "content": "Saved."})
        return NS(choices=[NS(finish_reason="stop", message=msg)])


def test_visitor_can_paste_their_own_key(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setattr(config, "DEMO_MAX_AI_REQUESTS", 0)  # shared key would be blocked...
    monkeypatch.setattr(config, "api_key", lambda: None)       # ...and there is no shared key at all
    monkeypatch.setattr(agent_module, "make_client", lambda key=None: _FakeClient(key))
    _FakeClient.keys = []

    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.chat_input[0].set_value("Paid 30 for taxi").run()
    assert "I need a free key from Google" in at.session_state.chat[-1]["text"]

    at.sidebar.text_input(key="visitor_key").input("  visitor-key-123  ").run()
    at.chat_input[0].set_value("Paid 30 for taxi").run()
    assert not at.exception
    assert at.session_state.chat[-1]["text"] == "Saved."   # the visitor's key is not capped
    assert _FakeClient.keys == ["visitor-key-123"]          # spaces trimmed, their key used


def test_dashboard_tabs_and_budget_form(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    next(b for b in at.sidebar.button if b.label == "Try with example money").click().run()
    assert [t.label.split(": ", 1)[-1] for t in at.tabs] == ["Overview", "Spending", "Budgets", "History"]
    page = "".join(m.value for m in at.markdown)
    for label in ["Money in", "Spent", "Left", "By month end"]:  # the four money cards
        assert f'<div class="stat-label">{label}</div>' in page
    assert "of this month's money" in page  # money used vs. month gone

    form_select = next(s for s in at.selectbox if s.label == "Category")
    form_select.set_value("Education")
    next(n for n in at.number_input if n.label == "Monthly limit (birr)").set_value(2500)
    next(b for b in at.button if b.label == "Save budget").click().run()
    assert not at.exception
    limits = {b["category"]: b["monthly_limit"] for b in at.session_state.ledger.check_budgets()["budgets"]}
    assert limits["Education"] == 2500

    # Add a category of your own: it shows up in the budget form straight away.
    next(t for t in at.text_input if t.label == "New category").set_value("Church & Charity")
    next(b for b in at.button if b.label == "Add").click().run()
    assert not at.exception
    assert "Church & Charity" in at.session_state.ledger.own_categories()
    assert "Church & Charity" in next(s for s in at.selectbox if s.label == "Category").options[-2]
    next(t for t in at.text_input if t.label == "New category").set_value("transport")
    next(b for b in at.button if b.label == "Add").click().run()
    assert any("already a category" in w.value for w in at.warning)
    next(b for b in at.button if b.label == "Remove").click().run()
    assert at.session_state.ledger.own_categories() == []


def test_quick_question_chip_asks_the_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "api_key", lambda: "test-key")
    monkeypatch.setattr(agent_module, "make_client", lambda key=None: _FakeClient(key))
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    chips = at.button_group(key="quick_pick_English_1")
    chips.set_value(["How does equb work?"] if chips.proto.click_mode else "How does equb work?").run()
    assert not at.exception
    assert at.session_state.chat[0]["text"] == "How does an equb work?"
    assert at.session_state.chat[1]["text"] == "Saved."  # the fake AI's reply


def test_a_ledger_from_before_an_update_is_replaced(tmp_path, monkeypatch):
    # Streamlit reloads changed code, but an open tab keeps objects made by the old code.
    # Seen live: the dashboard called get_cash_flow on an old Ledger and crashed.
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DEMO_MODE", True)

    class OldLedger:
        pass

    at = AppTest.from_file("../app.py", default_timeout=30)
    at.session_state["ledger"] = OldLedger()
    at.run()
    assert not at.exception
    assert at.session_state.ledger.get_cash_flow("this_month")["money_in"] > 0


def test_what_i_did_is_in_plain_words(tmp_path, monkeypatch):
    from test_agent_loop import FakeClient, call, completion
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "api_key", lambda: "test-key")
    fake = FakeClient([completion(tool_calls=[call("c1", "add_expense", {"amount": 200, "category": "Transport"})]),
                       completion(content="Saved 200 birr under Transport.")])
    monkeypatch.setattr(agent_module, "make_client", lambda key=None: fake)
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.chat_input[0].set_value("Paid 200 for a taxi").run()
    assert not at.exception
    steps = next(e for e in at.expander if e.label.startswith("What I did"))
    assert steps.label == "What I did (1 step)"
    assert "Saved 200 birr under Transport" in steps.markdown[0].value
    assert "add_expense" not in steps.markdown[0].value and "tokens" not in at.caption[-1].value


def test_example_money_from_the_getting_started_card(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.button(key="example_from_start").click().run()
    assert not at.exception
    assert at.session_state.ledger.get_spending("this_month")["total"] > 0
    assert not any("Let's get started" in m.value for m in at.markdown)


def test_a_new_loan_check_opens_its_tab(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.button(key="example_from_start").click().run()
    loan = at.session_state.ledger.check_loan_readiness(loan_amount=20000, months=12)
    at.session_state.last_loan = loan
    at.session_state.open_loan_tab = True
    at.run()
    assert not at.exception
    assert at.tabs[-1].label.endswith("Loan check")
    assert at.session_state.dash_tab.endswith("Loan check")


def test_one_language_switch_changes_the_page_and_the_check_ins(tmp_path, monkeypatch):
    from money_agent.agent import LANGUAGE_KEY
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.button_group(key="ui_language").set_value("አማርኛ").run()
    assert not at.exception
    assert at.session_state.ledger.memories()[LANGUAGE_KEY] == "Amharic"  # check-ins and Telegram follow it
    assert any("እንጀምር" in m.value for m in at.markdown)
    assert at.chat_input[0].placeholder.startswith("እዚህ ይጻፉ")

    at.button_group(key="ui_language").set_value("English").run()
    assert at.session_state.ledger.memories()[LANGUAGE_KEY] == "English"
    at.button(key="example_from_start").click().run()
    at.selectbox(key="tx_period_English").set_value("Last month").run()

    # Streamlit's test runner can't rerun a page whose dropdowns show translated names, so the Amharic
    # dashboard is checked last. (Switching back and forth was checked in a browser.)
    at.button_group(key="ui_language").set_value("አማርኛ").run()
    assert not at.exception
    assert [t.label.split(": ", 1)[-1] for t in at.tabs] == ["አጠቃላይ", "ወጪ", "በጀቶች", "ታሪክ"]
    page = "".join(m.value for m in at.markdown)
    assert '<div class="stat-label">ገቢ</div>' in page and "ከዚህ ወር ገንዘብ" in page
    assert any(b.label == "በምሳሌ ገንዘብ ይሞክሩ" for b in at.sidebar.button)
    category = next(s for s in at.selectbox if s.label == "ዘርፍ")
    assert "🍲 ምግብና መጠጥ" in category.options  # shown in Amharic; saved data keeps the English name
    assert at.session_state["tx_period_Amharic"] == "Last month"  # the chosen period came along


def test_language_set_elsewhere_is_followed_and_kept(tmp_path, monkeypatch):
    # /amharic on Telegram saves the same preference; loading example money must not wipe it.
    from money_agent.agent import LANGUAGE_KEY
    from money_agent.db import connect
    from money_agent.tools import Ledger
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    Ledger(connect(tmp_path / "money.db")).remember(LANGUAGE_KEY, "Amharic")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert at.button_group(key="ui_language").value == "አማርኛ"
    assert any("እንጀምር" in m.value for m in at.markdown)
    at.button(key="example_from_start").click().run()
    assert not at.exception
    assert at.session_state.ledger.memories()[LANGUAGE_KEY] == "Amharic"
    assert at.tabs[0].label.endswith("አጠቃላይ")


def test_amharic_chips_ask_in_amharic(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "api_key", lambda: "test-key")
    monkeypatch.setattr(agent_module, "make_client", lambda key=None: _FakeClient(key))
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.button_group(key="ui_language").set_value("አማርኛ").run()
    chips = at.button_group(key="quick_pick_Amharic_1")
    chips.set_value(["ዕቁብ እንዴት ይሠራል?"] if chips.proto.click_mode else "ዕቁብ እንዴት ይሠራል?").run()
    assert not at.exception
    assert at.session_state.chat[0]["text"] == "ዕቁብ እንዴት ይሠራል?"


def test_loan_check_in_amharic(tmp_path, monkeypatch):
    from money_agent.agent import LANGUAGE_KEY
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.button(key="example_from_start").click().run()
    at.session_state.ledger.remember(LANGUAGE_KEY, "Amharic")
    at.session_state.last_loan = at.session_state.ledger.check_loan_readiness(loan_amount=60000, months=12)
    at.session_state.open_loan_tab = True
    at.run()
    assert not at.exception
    assert at.tabs[-1].label.endswith("የብድር ፍተሻ")
    page = "".join(m.value for m in at.markdown)
    assert "የመመለስ ዕድል" in page and "**አቅሜ ይችላል?** 60,000 ብር" in page
    assert "How long the loan is" not in page and "የብድሩ ርዝመት" in page  # the scorecard questions too


def test_bank_message_box_adds_on_the_first_click_and_empties(tmp_path, monkeypatch):
    # The button used to be greyed out until the box lost focus, so right after a paste the first click did nothing.
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "api_key", lambda: "test-key")
    monkeypatch.setattr(agent_module, "make_client", lambda key=None: _FakeClient(key))
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    add = next(b for b in at.sidebar.button if b.label == "Add from this message")
    assert not add.disabled

    add.click().run()  # nothing pasted yet: a hint, and no AI call
    assert not at.exception and not at.session_state.chat
    assert any("Paste the message in the box first." in c.value for c in at.sidebar.caption)

    at.sidebar.text_area(key="sms_0").input("Your account 1000123456789 was debited ETB 80.00 at Bole Cafe").run()
    next(b for b in at.sidebar.button if b.label == "Add from this message").click().run()
    assert not at.exception
    assert at.session_state.chat[0]["text"] == "Here's a message from my bank"
    assert at.session_state.chat[1]["text"] == "Saved."
    assert at.sidebar.text_area(key="sms_1").value == ""  # emptied, so it isn't added twice


def test_example_money_asks_before_replacing_your_own_records(tmp_path, monkeypatch):
    from money_agent import db
    from money_agent.tools import Ledger
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    mine = Ledger(db.connect(tmp_path / "money.db"))
    mine.add_expense(600, "Shopping", note="Bracelet")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert [p.name for p in (tmp_path / "backups").iterdir()][0].startswith("money-")  # today's copy

    example = lambda: next(b for b in at.sidebar.button if b.label == "Try with example money")
    example().click().run()
    assert any("all 1 of your own records" in w.value for w in at.sidebar.warning)
    next(b for b in at.sidebar.button if b.label == "Cancel").click().run()
    assert at.session_state.ledger.real_record_count() == 1 and not at.sidebar.warning

    example().click().run()
    next(b for b in at.sidebar.button if b.label == "Replace").click().run()
    assert not at.exception
    assert at.session_state.ledger.real_record_count() == 0          # example money now
    copies = list((tmp_path / "backups").glob("*-before-example.db"))
    assert len(copies) == 1
    import sqlite3
    assert sqlite3.connect(copies[0]).execute("SELECT note FROM expenses").fetchall() == [("Bracelet",)]


def test_owner_sign_in_appears_when_the_secrets_arrive_after_start(tmp_path, monkeypatch):
    """On Streamlit Cloud, secrets saved while the app runs reach the environment, not the settings read at start."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "DEMO_MODE", True)
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not any(e.label == "Owner sign-in" for e in at.sidebar.expander)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@example.invalid/db")
    monkeypatch.setenv("OWNER_PASSWORD", "long secret phrase")
    at.run()
    assert not at.exception
    assert any(e.label == "Owner sign-in" for e in at.sidebar.expander)
    assert at.session_state.ledger.real_record_count() == 0       # visitors still get example money
