"""RAG: a small library of money guides the agent can search before it gives advice.

    knowledge/*.md            the guides, one topic per file, split into sections by "## "
    search_guides (a tool)    the agent decides when to look something up ("agentic RAG")

How a search works:
  1. Each guide section is one chunk. Its text is turned into an embedding (a list of numbers
     that captures its meaning) with the same AI provider, once, and cached.
  2. The question is embedded the same way, and the closest chunks by cosine similarity win.
  3. Without embeddings (no key, offline, Ollama without an embedding model, tests) it falls
     back to keyword search (BM25), so the tool always answers.
The agent then writes its reply from the chunks it got back, names the guide, and combines it
with the user's own numbers from the other tools. That is the "augmented generation" part.

Answers come only from the guides. Similarity alone can't tell "covered" from "not covered" (an
income-tax question scores about as close to the budgeting guide as a real budgeting question), so
there are two checks: a floor that drops clearly unrelated sections, and an instruction that the
agent must confirm the passages really answer the question. When they don't, it says the topic
isn't in its guides yet and offers what it does cover, instead of answering from general knowledge.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import config

GUIDES_DIR = config.PROJECT_ROOT / "knowledge"
TOP_K = 3
# Below this similarity a chunk is too far from the question to be worth showing. Measured with
# gemini-embedding-001: questions the guides cover score 0.61-0.83 against their best section;
# questions they don't cover (tax, shares, bitcoin, visas...) score 0.52-0.65.
MIN_SIMILARITY = 0.60
# From here up a match is close; below it, it's often a nearby topic, not an answer.
CLOSE_MATCH = 0.68

NOT_FOUND = ("This question isn't covered by the guides. Don't answer it from your own knowledge, and don't "
             "give rates, prices, laws or figures. Say kindly that it isn't in your money guides yet, then offer "
             "what you can help with: one or two of the guide topics below that are nearest to it, or a look at "
             "the user's own spending, income and budgets.")
HOW_TO_USE = ("Answer only from these passages. First check they really answer the question: a passage about a "
              "nearby topic is not an answer (a budgeting passage doesn't answer a tax question). If they answer "
              "it, base your reply on them, name the guide you used, and add the user's own numbers from the "
              "other tools when that helps. If they don't, treat it as not found: " + NOT_FOUND)

Embedder = Callable[[list[str]], list[list[float]]]
_VECTOR_CACHE: dict[str, list[list[float]]] = {}  # shared by every chat in this process

_STOPWORDS = set("""a an the and or but if of to in on at for from by with as is are was were be been it its this that
these those i me my you your we our they their he she his her them do does did how what when where which who why can
could should would will shall may might much many more most some any no not so than too very just about into over
also only up out""".split())


@dataclass(frozen=True)
class Chunk:
    guide: str      # the guide's title
    section: str    # the section heading
    text: str
    source: str     # file name, e.g. emergency-fund.md

    @property
    def full_text(self) -> str:
        return f"{self.guide}. {self.section}. {self.text}"


_LOADED: dict[str, list[Chunk]] = {}  # brand id -> its library


def default_chunks() -> list[Chunk]:
    """The guide library, read from disk once per process: the shared guides, plus a white-label
    partner's own guides (brands/<brand>/guides) when a brand is chosen."""
    from .branding import current
    brand = current()
    if brand.id not in _LOADED:
        _LOADED[brand.id] = load_chunks() + (load_chunks(brand.guides_dir) if brand.guides_dir else [])
    return _LOADED[brand.id]


def load_chunks(folder: Path = GUIDES_DIR) -> list[Chunk]:
    chunks = []
    for path in sorted(folder.glob("*.md")):
        guide, section, lines = path.stem.replace("-", " ").capitalize(), "", []

        def flush() -> None:
            text = " ".join(" ".join(lines).split())
            if text:
                chunks.append(Chunk(guide, section or guide, text, path.name))

        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                guide = line[2:].strip()
            elif line.startswith("## "):
                flush()
                section, lines = line[3:].strip(), []
            else:
                lines.append(line)
        flush()
    return chunks


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"\w+", text.lower()) if t not in _STOPWORDS and len(t) > 1]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class KnowledgeBase:
    def __init__(self, chunks: list[Chunk] | None = None, embed: Embedder | None = None,
                 cache_path: Path | None = None):
        self.chunks = chunks if chunks is not None else default_chunks()
        self.embed = embed            # set by the agent; None means keyword search only
        self.cache_path = cache_path
        self._vectors: list[list[float]] | None = None
        self._bm25 = _BM25([_tokens(c.full_text) for c in self.chunks])

    # ---------------------------------------------------------- search
    def search(self, query: str, top_k: int = TOP_K) -> dict:
        query = " ".join(str(query or "").split())
        if not query:
            return {"error": "Give a question or topic to search for."}
        method, ranked = "keyword", None
        if self.embed is not None:
            try:
                ranked = self._semantic(query)
                method = "semantic"
            except Exception:  # no embedding model, offline, rate limit: keyword search still answers
                ranked = None
        if ranked is None:
            ranked = self._keyword(query)
        hits = []
        for c, score in ranked[:top_k]:
            hit = {"guide": c.guide, "section": c.section, "text": c.text, "source": c.source,
                   "relevance": round(score, 2)}
            if method == "semantic":
                hit["match"] = "close" if score >= CLOSE_MATCH else "loose: check it really answers the question"
            hits.append(hit)
        result = {"query": query, "search_method": method, "found": bool(hits), "results": hits}
        if hits:
            result["how_to_use"] = HOW_TO_USE
        else:
            result["note"] = NOT_FOUND
        result["topics_the_guides_cover"] = self.topics()
        return result

    def topics(self) -> list[str]:
        """The guide titles, in library order: what the assistant can give advice on."""
        return list(dict.fromkeys(c.guide for c in self.chunks))

    def _semantic(self, query: str) -> list[tuple[Chunk, float]]:
        vectors = self._chunk_vectors()
        q = self.embed([query])[0]
        scored = [(c, _cosine(q, v)) for c, v in zip(self.chunks, vectors)]
        scored = [s for s in scored if s[1] >= MIN_SIMILARITY]
        return sorted(scored, key=lambda s: -s[1])

    def _keyword(self, query: str) -> list[tuple[Chunk, float]]:
        scores = self._bm25.scores(_tokens(query))
        top = max(scores, default=0) or 1
        scored = [(c, s / top) for c, s in zip(self.chunks, scores) if s > 0]
        return sorted(scored, key=lambda s: -s[1])

    def _chunk_vectors(self) -> list[list[float]]:
        """Embed every chunk once. Cached on disk by content, so a restart doesn't redo it."""
        if self._vectors is not None:
            return self._vectors
        key = hashlib.sha256(json.dumps([c.full_text for c in self.chunks] + [config.EMBED_MODEL])
                             .encode()).hexdigest()
        if key in _VECTOR_CACHE:
            self._vectors = _VECTOR_CACHE[key]
            return self._vectors
        if self.cache_path and self.cache_path.is_file():
            try:
                cached = json.loads(self.cache_path.read_text())
                if cached.get("key") == key:
                    self._vectors = _VECTOR_CACHE[key] = cached["vectors"]
                    return self._vectors
            except (OSError, ValueError, KeyError):
                pass
        vectors = []
        for i in range(0, len(self.chunks), 50):  # stay under the provider's batch limit
            vectors += self.embed([c.full_text for c in self.chunks[i:i + 50]])
        self._vectors = _VECTOR_CACHE[key] = vectors
        if self.cache_path:
            try:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                self.cache_path.write_text(json.dumps({"key": key, "vectors": vectors}))
            except OSError:
                pass  # a read-only disk only costs a re-embed next start
        return vectors


class _BM25:
    """Classic keyword ranking: rare words that appear in a chunk count most."""

    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = [Counter(d) for d in docs], k1, b
        self.lengths = [len(d) for d in docs]
        self.avg = (sum(self.lengths) / len(docs)) if docs else 0
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for counts, length in zip(self.docs, self.lengths):
            s = 0.0
            for t in query:
                f = counts.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
            out.append(s)
        return out


def openai_embedder(get_client: Callable[[], object]) -> Embedder:
    """Embeddings through the same OpenAI-compatible client the agent uses (Gemini or Ollama)."""
    def embed(texts: list[str]) -> list[list[float]]:
        response = get_client().embeddings.create(model=config.EMBED_MODEL, input=texts)
        return [d.embedding for d in response.data]
    return embed
