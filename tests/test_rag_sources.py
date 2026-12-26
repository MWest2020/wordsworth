# SPDX-License-Identifier: MIT
"""Which sources /ask reads (change contextual-passages-and-rerank)."""
import pytest

from wordsworth import ask_sources, rag_sources
from wordsworth.embedder import DeterministicEmbedder
from wordsworth.generator import Answer
from wordsworth.hybrid import hybrid_search
from wordsworth.passages import embed_passages, split
from wordsworth.rag import ask
from wordsworth.rerank import OverlapReranker, RerankError
from wordsworth.search_index import InMemoryIndex

FILLER = " ".join(f"woord{i}" for i in range(400))
LONG = f"{FILLER} het windpark en de natuurcompensatie zijn afgesproken {FILLER}"
DOCS = {"long": LONG, "short": "een kapvergunning voor een boom in Winterswijk",
        "other": "parkeervergunningen in de gemeente Haarlem"}


def _index(passages=True):
    emb, idx = DeterministicEmbedder(dim=64), InMemoryIndex()
    for d, text in DOCS.items():
        idx.index(d, text, d, vector=emb.embed([text])[0], dossiers=[f"ds-{d}"],
                  passages=embed_passages(emb, text) if passages else None)
    return idx, emb


class Recorder:
    def __init__(self):
        self.seen = []

    def generate(self, query, sources):
        self.seen = list(sources)
        return Answer("x", [s.document_id for s in sources])


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for name in ("WORDSWORTH_ASK_SOURCES", "WORDSWORTH_RERANK",
                 "WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS", "WORDSWORTH_RERANK_CANDIDATES"):
        monkeypatch.delenv(name, raising=False)


def test_default_is_todays_top_k_whole_documents():
    idx, emb = _index()
    rec = Recorder()
    ask("windpark", idx, emb, rec, k=2)
    hits = hybrid_search(idx, emb, "windpark", size=2)
    assert [(s.document_id, s.text) for s in rec.seen] == [(h.document_id, h.text) for h in hits]


def test_passage_sources_are_passages_grouped_per_document(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "passages")
    idx, emb = _index()
    rec = Recorder()
    ask("windpark natuurcompensatie", idx, emb, rec, k=2)
    assert rec.seen[0].document_id == "long"
    assert "windpark" in rec.seen[0].text
    assert len(rec.seen[0].text) < len(LONG)               # not the whole document
    parts = sum(s.text.count("[...]") + 1 for s in rec.seen)
    assert parts <= 2


def test_rerank_decides_the_order(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "passages")
    monkeypatch.setenv("WORDSWORTH_RERANK", "on")
    idx, emb = _index()
    got = rag_sources.sources("kapvergunning boom winterswijk", idx, emb, 1,
                              reranker=OverlapReranker())
    assert [s.document_id for s in got] == ["short"]


def test_a_failing_reranker_raises(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "passages")
    monkeypatch.setenv("WORDSWORTH_RERANK", "on")

    class Down:
        def scores(self, query, texts):
            raise RerankError("down")
    idx, emb = _index()
    with pytest.raises(RerankError):
        rag_sources.sources("windpark", idx, emb, 2, reranker=Down())


def test_rerank_without_passages_is_refused(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_RERANK", "on")
    idx, emb = _index()
    with pytest.raises(ValueError):
        rag_sources.sources("windpark", idx, emb, 2)


def test_documents_without_passage_vectors_are_an_error(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "passages")
    idx, emb = _index(passages=False)
    with pytest.raises(ask_sources.PassageMismatch):
        rag_sources.sources("windpark", idx, emb, 2)


def test_stored_vectors_of_another_text_are_an_error():
    with pytest.raises(ask_sources.PassageMismatch):
        ask_sources.from_texts({"a": LONG}, {"a": [[1.0]]})


def test_small_scoped_dossier_is_read_whole(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS", "1000")
    idx, emb = _index()
    got = rag_sources.sources("iets", idx, emb, 5, only=["ds-short"])
    assert [(s.document_id, s.text) for s in got] == [("short", DOCS["short"])]


def test_large_scoped_dossier_is_retrieved(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS", "10")
    idx, emb = _index()
    got = rag_sources.sources("windpark", idx, emb, 5, only=["ds-long"])
    assert [s.document_id for s in got] == ["long"]
    assert rag_sources.whole_dossier(idx, ["ds-long"], 10) is None


def test_unknown_setting_value_is_an_error(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "passage")
    idx, emb = _index()
    with pytest.raises(ValueError):
        rag_sources.sources("windpark", idx, emb, 2)


def test_documents_follow_their_best_passage():
    ps = ask_sources.from_texts({"a": LONG, "b": "boom"}, None)
    assert len(ps) == len(split(LONG)) + 1
    assert ask_sources.documents([ps[-1], ps[0], ps[1]]) == ["b", "a"]


def test_a_document_missing_from_the_vectors_is_an_error():
    with pytest.raises(ask_sources.PassageMismatch):
        ask_sources.from_texts({"a": "boom"}, {})


def test_scope_alle_never_reads_a_dossier_whole(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS", "1000")
    idx, emb = _index()
    assert rag_sources.whole_dossier(idx, None, 1000) is None
    assert rag_sources.whole_dossier(idx, ["ds-short", "ds-other"], 1000) is None


def test_a_budget_past_the_generators_window_is_refused(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS", "100000")
    idx, emb = _index()
    with pytest.raises(ValueError):
        rag_sources.sources("iets", idx, emb, 5, only=["ds-short"])


def test_a_null_stored_vector_is_an_error():
    with pytest.raises(ask_sources.PassageMismatch):
        ask_sources.from_texts({"a": "boom"}, {"a": [[0.0, 0.0]]})


def test_a_vector_ranking_over_a_passage_without_vector_is_an_error():
    ps = ask_sources.from_texts({"a": "boom"}, None)
    with pytest.raises(ask_sources.PassageMismatch):
        ask_sources.fuse(ps, "boom", [1.0, 0.0], 10)


def test_no_hits_is_no_sources(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "passages")
    assert rag_sources.sources("niets", InMemoryIndex(), DeterministicEmbedder(dim=64), 3) == []


def test_rerank_reads_at_least_k_candidates(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "passages")
    monkeypatch.setenv("WORDSWORTH_RERANK", "on")
    monkeypatch.setenv("WORDSWORTH_RERANK_CANDIDATES", "1")
    seen = []

    class Count:
        def scores(self, query, texts):
            seen.append(len(texts))
            return [0.0] * len(texts)
    idx, emb = _index()
    rag_sources.sources("windpark boom parkeervergunningen", idx, emb, 3, reranker=Count())
    assert seen and seen[0] >= 3


def test_a_typo_in_the_sources_switch_fails_even_on_a_whole_dossier(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_ASK_SOURCES", "pasages")
    monkeypatch.setenv("WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS", "1000")
    idx, emb = _index()
    with pytest.raises(ValueError):
        rag_sources.sources("iets", idx, emb, 5, only=["ds-short"])


def test_a_non_finite_stored_vector_is_an_error():
    with pytest.raises(ask_sources.PassageMismatch):
        ask_sources.from_texts({"a": "boom"}, {"a": [[float("nan"), 1.0]]})
