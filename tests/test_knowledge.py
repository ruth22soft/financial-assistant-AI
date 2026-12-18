"""The guide library (RAG): loading, keyword and semantic search, and the search_guides tool."""
import json
from datetime import date

import pytest

from money_agent import db, knowledge
from money_agent.knowledge import Chunk, KnowledgeBase, load_chunks
from money_agent.tools import Ledger, openai_tools, run_tool

@pytest.fixture(autouse=True)
def fresh_vector_cache():
    """Vectors are cached per process by chunk text; each test's fake embedder must start clean."""
    knowledge._VECTOR_CACHE.clear()
    yield
    knowledge._VECTOR_CACHE.clear()


CHUNKS = [
    Chunk("Equb", "How an equb works", "Members pay the same amount each round and one member takes the pot.", "e.md"),
    Chunk("Emergency fund", "How much", "Aim for three to six months of essential expenses.", "f.md"),
    Chunk("Scams", "PIN", "Never share your PIN or one-time code with anyone.", "s.md"),
]


def test_every_guide_loads_with_sections():
    chunks = load_chunks()
    sources = {c.source for c in chunks}
    assert len(sources) >= 10 and len(chunks) > len(sources)
    assert all(c.text and c.section and c.guide for c in chunks)


def test_keyword_search_finds_the_right_guide():
    result = KnowledgeBase(CHUNKS).search("how does an equb pot work")
    assert result["search_method"] == "keyword"
    assert result["results"][0]["source"] == "e.md"


def test_off_topic_question_finds_nothing_and_says_so():
    result = KnowledgeBase(CHUNKS).search("capital of France")
    assert result["results"] == [] and result["found"] is False
    assert "Don't answer it from your own knowledge" in result["note"]
    assert result["topics_the_guides_cover"] == ["Equb", "Emergency fund", "Scams"]  # so it can offer them


def test_found_passages_come_with_a_check_they_really_answer():
    result = KnowledgeBase(CHUNKS).search("how does an equb pot work")
    assert result["found"] is True
    assert "really answer the question" in result["how_to_use"]
    assert "isn't in your money guides yet" in result["how_to_use"]  # the fallback, if they don't


def test_semantic_matches_are_marked_close_or_loose():
    def embed(texts):  # the question sits between the equb chunk (close) and the fund chunk (loose)
        out = []
        for t in texts:
            if "Members pay" in t:
                out.append([1.0, 0.0])
            elif "three to six" in t:
                out.append([0.0, 1.0])
            elif "PIN" in t:
                out.append([-1.0, 0.0])
            else:
                out.append([0.8, 0.62])
        return out

    hits = KnowledgeBase(CHUNKS, embed=embed).search("pots and funds")["results"]
    assert [h["source"] for h in hits] == ["e.md", "f.md"]
    assert hits[0]["match"] == "close" and hits[1]["match"].startswith("loose")


def test_semantic_search_ranks_by_meaning():
    # A fake embedder: each text becomes a direction; the question points at the scam chunk.
    def embed(texts):
        return [[1.0, 0.0, 0.0] if "PIN" in t or "phone" in t else [0.0, 1.0, 0.0] for t in texts]

    result = KnowledgeBase(CHUNKS, embed=embed).search("someone on the phone wants my code")
    assert result["search_method"] == "semantic"
    assert [h["source"] for h in result["results"]] == ["s.md"]  # the others are below the similarity floor


def test_embedding_failure_falls_back_to_keywords():
    def broken(texts):
        raise RuntimeError("offline")

    result = KnowledgeBase(CHUNKS, embed=broken).search("emergency fund months")
    assert result["search_method"] == "keyword" and result["results"][0]["source"] == "f.md"


def test_vectors_are_cached_on_disk(tmp_path):
    calls = []

    def embed(texts):
        calls.append(len(texts))
        return [[float(i), 1.0] for i, _ in enumerate(texts)]

    path = tmp_path / "index.json"
    chunks = [Chunk("G", "S", f"unique text {i} for cache test {path}", "g.md") for i in range(3)]
    KnowledgeBase(chunks, embed=embed, cache_path=path).search("q")
    assert path.is_file()
    calls.clear()
    from money_agent import knowledge
    knowledge._VECTOR_CACHE.clear()  # a fresh process: only the disk cache is left
    KnowledgeBase(chunks, embed=embed, cache_path=path).search("q")
    assert calls == [1]  # only the question was embedded, not the chunks again


def test_search_guides_is_a_tool_the_agent_can_call():
    assert "search_guides" in {t["function"]["name"] for t in openai_tools()}
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 12, 14))
    output, is_error = run_tool(ledger, "search_guides", {"query": "how does an equb work"})
    assert not is_error
    assert json.loads(output)["results"][0]["source"] == "equb-and-iddir.md"
    _, is_error = run_tool(ledger, "search_guides", {"query": "  "})
    assert is_error


def test_daily_spending_includes_days_with_nothing():
    ledger = Ledger(db.connect(":memory:"), today=lambda: date(2026, 12, 3))
    ledger.add_expense(100, "Transport", spent_on="2026-12-01")
    ledger.add_expense(50, "Groceries", spent_on="2026-12-03")
    days = ledger.daily_spending("this_month")
    assert [d["total"] for d in days] == [100, 0, 50]
    assert [d["total"] for d in ledger.daily_spending("this_month", exclude={"Transport"})] == [0, 0, 50]
    assert [e["amount"] for e in ledger.expenses_in("this_month")] == [50, 100]
