# SPDX-License-Identifier: MIT
"""/ask requires a dossier scope, as /search does (change ask-requires-dossier)."""
from fastapi.testclient import TestClient

from wordsworth import dossiers
from wordsworth.api import create_app
from wordsworth.embedder import DeterministicEmbedder
from wordsworth.generator import DeterministicGenerator
from wordsworth.search_index import InMemoryIndex


class Counting(DeterministicGenerator):
    calls = 0

    def generate(self, query, sources):
        Counting.calls += 1
        return super().generate(query, sources)


def _client(session_factory):
    Counting.calls = 0
    with session_factory() as s:
        a, b = dossiers.ensure(s, "zaak-a"), dossiers.ensure(s, "zaak-b")
        ida, idb = str(a.id), str(b.id)
        s.commit()
    emb, index = DeterministicEmbedder(dim=64), InMemoryIndex()
    for doc_id, text, ds in (("a", "vergunning hier", ida), ("b", "vergunning elders", idb)):
        index.index(doc_id, text, doc_id, vector=emb.embed([text])[0], dossiers=[ds])
    return TestClient(create_app(session_factory=session_factory, search_index=index,
                                 embedder=emb, generator=Counting()))


def test_a_scoped_ask_reads_only_that_dossier(session_factory):
    c = _client(session_factory)
    body = c.get("/ask", params={"q": "vergunning", "k": 5, "dossier": "zaak-a"}).json()
    assert body["citations"] == ["a"]


def test_without_a_dossier_ask_is_a_400_and_no_model_is_called(session_factory):
    c = _client(session_factory)
    r = c.get("/ask", params={"q": "vergunning", "k": 5})
    assert r.status_code == 400
    assert "name a dossier" in r.json()["detail"]
    assert Counting.calls == 0


def test_alle_asks_over_every_dossier(session_factory):
    c = _client(session_factory)
    body = c.get("/ask", params={"q": "vergunning", "k": 5, "dossier": "alle"}).json()
    assert set(body["citations"]) == {"a", "b"}


def test_an_unknown_dossier_is_a_400(session_factory):
    c = _client(session_factory)
    r = c.get("/ask", params={"q": "vergunning", "dossier": "bestaat-niet"})
    assert r.status_code == 400


def test_without_a_database_ask_answers_unscoped():
    """No dossier store, nothing to scope to: /ask answers over everything,
    as /search does there (spec dossiers, 'A search states its scope')."""
    emb, index = DeterministicEmbedder(dim=64), InMemoryIndex()
    for doc_id, text, ds in (("a", "vergunning hier", "x"), ("b", "vergunning elders", "y")):
        index.index(doc_id, text, doc_id, vector=emb.embed([text])[0], dossiers=[ds])
    c = TestClient(create_app(search_index=index, embedder=emb, generator=Counting()))
    r = c.get("/ask", params={"q": "vergunning", "k": 5})
    assert r.status_code == 200 and set(r.json()["citations"]) == {"a", "b"}
