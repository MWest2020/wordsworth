# SPDX-License-Identifier: MIT
"""/ask takes an optional dossier scope (change contextual-passages-and-rerank)."""
from fastapi.testclient import TestClient

from wordsworth import dossiers
from wordsworth.api import create_app
from wordsworth.embedder import DeterministicEmbedder
from wordsworth.generator import DeterministicGenerator
from wordsworth.search_index import InMemoryIndex


def _client(session_factory):
    with session_factory() as s:
        a, b = dossiers.ensure(s, "zaak-a"), dossiers.ensure(s, "zaak-b")
        ida, idb = str(a.id), str(b.id)
        s.commit()
    emb, index = DeterministicEmbedder(dim=64), InMemoryIndex()
    for doc_id, text, ds in (("a", "vergunning hier", ida), ("b", "vergunning elders", idb)):
        index.index(doc_id, text, doc_id, vector=emb.embed([text])[0], dossiers=[ds])
    return TestClient(create_app(session_factory=session_factory, search_index=index,
                                 embedder=emb, generator=DeterministicGenerator()))


def test_a_scoped_ask_reads_only_that_dossier(session_factory):
    c = _client(session_factory)
    body = c.get("/ask", params={"q": "vergunning", "k": 5, "dossier": "zaak-a"}).json()
    assert body["citations"] == ["a"]


def test_without_a_dossier_ask_searches_every_dossier_as_before(session_factory):
    c = _client(session_factory)
    body = c.get("/ask", params={"q": "vergunning", "k": 5}).json()
    assert set(body["citations"]) == {"a", "b"}


def test_an_unknown_dossier_is_a_400(session_factory):
    c = _client(session_factory)
    r = c.get("/ask", params={"q": "vergunning", "dossier": "bestaat-niet"})
    assert r.status_code == 400
