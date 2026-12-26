# SPDX-License-Identifier: MIT
"""The rerank seam: llama.cpp's /v1/rerank, hard errors, stable ties."""
import io
import json

import pytest

from wordsworth import rerank as rr


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _serve(monkeypatch, results, seen=None):
    def fake(req, timeout=None):
        if seen is not None:
            seen.append(json.loads(req.data))
        return _Resp(json.dumps({"results": results}).encode())
    monkeypatch.setattr(rr.urllib.request, "urlopen", fake)


def test_scores_come_back_in_the_order_given(monkeypatch):
    seen = []
    _serve(monkeypatch, [{"index": 1, "relevance_score": 2.0},
                         {"index": 0, "relevance_score": -1.0}], seen)
    r = rr.HttpReranker("http://x", max_words=2)
    assert r.scores("q", ["a b c", "d e f"]) == [-1.0, 2.0]
    assert seen[0]["documents"] == ["a b", "d e"]          # clipped to max_words


def test_a_short_answer_is_an_error(monkeypatch):
    _serve(monkeypatch, [{"index": 0, "relevance_score": 1.0}])
    with pytest.raises(rr.RerankError):
        rr.HttpReranker("http://x").scores("q", ["a", "b"])


def test_unreachable_is_an_error(monkeypatch):
    def boom(*a, **k):
        raise OSError("refused")
    monkeypatch.setattr(rr.urllib.request, "urlopen", boom)
    with pytest.raises(rr.RerankError):
        rr.HttpReranker("http://x").scores("q", ["a"])


def test_rerank_orders_by_score_and_keeps_ties_in_place():
    order = rr.rerank(rr.OverlapReranker(), "windpark natuur", [
        "boom", "windpark", "windpark natuur", "boom"])
    assert order == [2, 1, 0, 3]


def test_clip():
    assert rr.clip("a b c", 0) == "a b c"
    assert rr.clip("a b c", 2) == "a b"


def test_duplicate_indices_are_an_error(monkeypatch):
    _serve(monkeypatch, [{"index": 0, "relevance_score": 1.0},
                         {"index": 0, "relevance_score": 2.0},
                         {"index": 1, "relevance_score": 0.5}])
    with pytest.raises(rr.RerankError):
        rr.HttpReranker("http://x").scores("q", ["a", "b"])


def test_a_score_that_is_not_a_number_is_an_error():
    class Nan:
        def scores(self, query, texts):
            return [float("nan")] * len(texts)
    with pytest.raises(rr.RerankError):
        rr.rerank(Nan(), "q", ["a", "b"])
