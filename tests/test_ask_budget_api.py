# SPDX-License-Identifier: MIT
"""/ask reports what it sent and refuses what cannot fit (ask-fits-the-window)."""
from fastapi.testclient import TestClient

from wordsworth.api import create_app
from wordsworth.embedder import DeterministicEmbedder
from wordsworth.generator import DeterministicGenerator
from wordsworth.search_index import InMemoryIndex


class Counting(DeterministicGenerator):
    calls = 0

    def generate(self, query, sources):
        Counting.calls += 1
        return super().generate(query, sources)


def _client():
    emb, index = DeterministicEmbedder(dim=64), InMemoryIndex()
    for doc_id, text in [("d1", "parkeren in Haarlem"), ("d2", "iets over honden")]:
        index.index(doc_id, text, doc_id, vector=emb.embed([text])[0])
    return TestClient(create_app(search_index=index, embedder=emb, generator=Counting()))


def test_ask_returns_the_budget_it_used():
    body = _client().get("/ask", params={"q": "parkeren", "k": 2}).json()
    assert body["budget"]["num_ctx"] == 4096
    assert body["budget"]["sources_sent"] == 2
    assert body["budget"]["sources_dropped"] == [] and body["budget"]["source_cut"] is None


def test_a_question_too_long_for_the_window_is_a_422_and_no_model_call(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_LLM_NUM_CTX", "1024")
    monkeypatch.setenv("WORDSWORTH_LLM_NUM_PREDICT", "256")
    Counting.calls = 0
    r = _client().get("/ask", params={"q": "parkeren " * 400, "k": 2})
    assert r.status_code == 422
    assert "too long" in r.json()["detail"]
    assert Counting.calls == 0
