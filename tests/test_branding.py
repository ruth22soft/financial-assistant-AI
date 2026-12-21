"""White label: the same assistant under a partner's brand, with the partner's own guides."""
from datetime import date

from streamlit.testing.v1 import AppTest

from money_agent import branding, config, db, knowledge
from money_agent.agent import build_system_prompt
from money_agent.knowledge import KnowledgeBase
from money_agent.tools import Ledger


def test_no_brand_is_our_own_money_assistant(monkeypatch):
    monkeypatch.setattr(config, "BRAND", "")
    brand = branding.current()
    assert brand.app_title == "Money Assistant" and not brand.white_label
    assert branding.load("does-not-exist") == branding.Brand()


def test_sample_partner_brand_loads(monkeypatch):
    monkeypatch.setattr(config, "BRAND", "brightway")
    brand = branding.current()
    assert brand.partner == "Brightway Bank" and brand.assistant_name == "Bright"
    assert brand.white_label and brand.guides_dir is not None and len(brand.gradient) == 3


def test_partner_guides_join_the_library_and_answer_its_questions(monkeypatch):
    monkeypatch.setattr(config, "BRAND", "brightway")
    chunks = knowledge.default_chunks()
    assert any(c.source == "brightway-bank.md" for c in chunks)
    assert any(c.source == "emergency-fund.md" for c in chunks)  # the shared guides are still there
    hit = KnowledgeBase(chunks).search("brightway salary advance fee")["results"][0]
    assert hit["source"] == "brightway-bank.md" and "2%" in hit["text"]


def test_assistant_introduces_itself_as_the_partners(monkeypatch):
    monkeypatch.setattr(config, "BRAND", "brightway")
    prompt = build_system_prompt(Ledger(db.connect(":memory:"), today=lambda: date(2026, 12, 21)))
    assert prompt.startswith("You are Bright, the personal money assistant that Brightway Bank offers")
    monkeypatch.setattr(config, "BRAND", "")
    prompt = build_system_prompt(Ledger(db.connect(":memory:"), today=lambda: date(2026, 12, 21)))
    assert prompt.startswith("You are a personal money assistant for one person in Ethiopia.")


def test_app_shows_the_partner_brand(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "money.db")
    monkeypatch.setattr(config, "BRAND", "brightway")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    page = "".join(m.value for m in at.markdown)
    assert "Brightway Money Coach" in page and "I'm Bright" in page
    assert any("Offered by Brightway Bank" in c.value for c in at.caption)
