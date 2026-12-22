# SPDX-License-Identifier: MIT
"""A search fetches the text and vector of the hits it keeps, not of the whole
recall set, and embeds the question once per page (#621).

The order must not change: under "rrf" the recall stage fixes it before any
source is fetched, so fetching fewer is the same answer, faster. Under
"cosine" every vector is needed, so nothing is cut.
"""
import io
import json
import urllib.error

import pytest

from wordsworth import embedder as embedder_mod
from wordsworth.embedder import EmbeddingUnavailable, OllamaEmbedder
from wordsworth.hybrid import hybrid_search
from wordsworth.opensearch_index import OpenSearchIndex
from wordsworth.search_index import Hit, InMemoryIndex


class _Client:
    """The two OpenSearch calls hybrid_search makes, recorded. `bm25` and `knn`
    are the ranked ids each query returns; `gone` ids are not found by mget."""

    def __init__(self, bm25, knn, gone=()):
        self._ranked = [bm25, knn]
        self.gone = set(gone)
        self.mgets: list[list[str]] = []

    def search(self, index, body):
        ids = self._ranked.pop(0)
        return {"hits": {"hits": [{"_id": i} for i in ids]}}

    def mget(self, body, index, _source):
        self.mgets.append(list(body["ids"]))
        return {"docs": [{"_id": i, "found": i not in self.gone,
                          "_source": {"object_key": f"k-{i}", "vector": [1.0, 0.0],
                                      "text": f"t-{i}"}}
                         for i in body["ids"]]}


def _ids(n, prefix):
    return [f"{prefix}{i:02d}" for i in range(n)]


def _search(client, **kw):
    return OpenSearchIndex(client, "idx", 2).hybrid_search("q", [1.0, 0.0], **kw)


def test_fetch_reads_only_the_kept_hits_in_fused_order():
    full = _search(_Client(_ids(50, "a"), _ids(50, "b")), recall=50)
    client = _Client(_ids(50, "a"), _ids(50, "b"))
    kept = _search(client, recall=50, fetch=10)
    assert [h.document_id for h in kept] == [h.document_id for h in full][:10]
    assert sum(len(m) for m in client.mgets) == 10


def test_without_fetch_the_whole_recall_set_is_read_as_before():
    client = _Client(_ids(50, "a"), _ids(50, "b"))
    hits = _search(client, recall=50)
    assert len(hits) == 50 and sum(len(m) for m in client.mgets) == 50


def test_a_missing_hit_is_refilled_from_the_next_ids():
    probe = _search(_Client(_ids(20, "a"), _ids(20, "b")), recall=40)
    order = [h.document_id for h in probe]
    client = _Client(_ids(20, "a"), _ids(20, "b"), gone={order[1], order[3]})
    kept = _search(client, recall=40, fetch=5)
    expected = [d for d in order if d not in {order[1], order[3]}][:5]
    assert [h.document_id for h in kept] == expected
    assert len(client.mgets) == 2


def test_hybrid_rrf_asks_for_size_and_cosine_for_everything():
    seen = []

    class _Index:
        def hybrid_search(self, query, query_vector, **kw):
            seen.append(kw.get("fetch"))
            return [Hit("x", 0.0, "k", [1.0, 0.0])]

    class _Embed:
        def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    hybrid_search(_Index(), _Embed(), "q", size=7, final="rrf")
    hybrid_search(_Index(), _Embed(), "q", size=7, final="cosine")
    assert seen == [7, None]


def test_in_memory_index_same_order_with_and_without_fetch():
    from wordsworth.embedder import DeterministicEmbedder

    emb = DeterministicEmbedder(dim=64)
    idx = InMemoryIndex()
    for i in range(30):
        text = f"besluit vergunning {i} " + ("parkeren " * (i % 5))
        idx.index(f"d{i:02d}", text, f"k{i}", vector=emb.embed([text])[0])
    full = hybrid_search(idx, emb, "parkeren vergunning", size=10, final="rrf")
    assert len(full) == 10
    direct = idx.hybrid_search("parkeren vergunning",
                               emb.embed(["parkeren vergunning"])[0], fetch=10)
    assert [h.document_id for h in direct] == [h.document_id for h in full]


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _counting_urlopen(calls, fail=False):
    def urlopen(req, timeout=None):
        calls.append(json.loads(req.data)["prompt"])
        if fail:
            raise urllib.error.URLError("down")
        return _Resp(json.dumps({"embedding": [0.5, 0.25]}).encode())
    return urlopen


def test_the_same_question_is_embedded_once(monkeypatch):
    calls = []
    monkeypatch.setattr(embedder_mod.urllib.request, "urlopen", _counting_urlopen(calls))
    e = OllamaEmbedder("http://ollama", "bge-m3", 2)
    first = e.embed(["wie besliste?"])
    second = e.embed(["wie besliste?"])
    assert first == second == [[0.5, 0.25]] and calls == ["wie besliste?"]
    second[0][0] = 9.0                       # a caller's copy, not the cache
    assert e.embed(["wie besliste?"]) == [[0.5, 0.25]]


def test_a_failure_is_not_remembered(monkeypatch):
    calls = []
    monkeypatch.setattr(embedder_mod.urllib.request, "urlopen",
                        _counting_urlopen(calls, fail=True))
    e = OllamaEmbedder("http://ollama", "bge-m3", 2)
    for _ in range(2):
        with pytest.raises(EmbeddingUnavailable):
            e.embed(["q"])
    assert len(calls) == 2


def test_long_texts_and_overflow_are_not_kept(monkeypatch):
    calls = []
    monkeypatch.setattr(embedder_mod.urllib.request, "urlopen", _counting_urlopen(calls))
    e = OllamaEmbedder("http://ollama", "bge-m3", 2)
    long = "x" * (OllamaEmbedder.RECENT_MAX_CHARS + 1)
    e.embed([long])
    e.embed([long])
    assert calls.count(long) == 2
    for i in range(OllamaEmbedder.RECENT_MAX + 1):
        e.embed([f"q{i}"])
    e.embed(["q0"])                          # evicted: the oldest went first
    assert calls.count("q0") == 2


def test_the_embedding_model_is_kept_loaded(monkeypatch):
    sent = []

    def urlopen(req, timeout=None):
        sent.append(json.loads(req.data))
        return _Resp(json.dumps({"embedding": [0.5, 0.25]}).encode())

    monkeypatch.setattr(embedder_mod.urllib.request, "urlopen", urlopen)
    OllamaEmbedder("http://ollama", "bge-m3", 2).embed(["vraag"])
    assert sent[0]["keep_alive"] == OllamaEmbedder.KEEP_ALIVE == "24h"
