# SPDX-License-Identifier: MIT
"""The rerank seam: a local cross-encoder scores (question, passage) pairs.

Change contextual-passages-and-rerank. Retrieval takes a wide candidate set;
a cross-encoder reads each candidate together with the question and scores
how well it answers, which a vector per text cannot do. The model is
`bge-reranker-v2-m3` (Apache-2.0), served by llama.cpp's ``llama-server
--reranking`` (MIT) over HTTP, as a GGUF pinned by its sha256 -- not linked in
process, so the api image does not grow a model runtime.

Deterministic for a given model and input: it scores, it does not generate.
A reranker that cannot answer is a `RerankError`, never the fused order passed
on as if it had been reranked (no silent fallbacks).

Cost is the catch on CPU, and the reason for ``max_words``: a cross-encoder
reads every candidate in full for every question. Measured on the agent host
(design.md, Decision 5): tens of tokens per second, so 150 whole passages are
many minutes, not seconds.
"""
from __future__ import annotations

import json
import math
import urllib.request
from typing import Protocol, runtime_checkable

from .ask_config import ask_settings


class RerankError(RuntimeError):
    """The reranker did not give one score per candidate."""


@runtime_checkable
class Reranker(Protocol):
    def scores(self, query: str, texts: list[str]) -> list[float]:
        """One score per text, in the order given; higher is more relevant."""
        ...


def clip(text: str, max_words: int) -> str:
    """The first ``max_words`` words, or the whole text when 0."""
    if max_words <= 0:
        return text
    return " ".join(text.split()[:max_words])


class HttpReranker:
    """``POST {url}/v1/rerank`` -- the llama.cpp server's (Jina-shaped) API."""

    def __init__(self, url: str, timeout: float = 600.0, max_words: int = 0):
        self.url, self.timeout, self.max_words = url.rstrip("/"), timeout, max_words

    @classmethod
    def from_config(cls) -> "HttpReranker":
        return cls(ask_settings.rerank_url, timeout=ask_settings.rerank_timeout,
                   max_words=ask_settings.rerank_max_words)

    def scores(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        body = json.dumps({"query": query, "top_n": len(texts),
                           "documents": [clip(t, self.max_words) for t in texts]}).encode()
        req = urllib.request.Request(f"{self.url}/v1/rerank", data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                results = json.loads(resp.read())["results"]
            by_index = {int(r["index"]): float(r["relevance_score"]) for r in results}
        except Exception as exc:          # network, timeout, HTTP, bad body
            raise RerankError(f"rerank failed: {type(exc).__name__}") from exc
        if len(results) != len(texts) or sorted(by_index) != list(range(len(texts))):
            raise RerankError(f"rerank answered {len(results)} scores for {len(by_index)} "
                              f"distinct of {len(texts)} candidates")
        return [by_index[i] for i in range(len(texts))]


class OverlapReranker:
    """Test double: the share of the question's words in the text. No model."""

    def scores(self, query: str, texts: list[str]) -> list[float]:
        words = set(query.lower().split())
        return [len(words & set(t.lower().split())) / (len(words) or 1) for t in texts]


def rerank(reranker: Reranker, query: str, texts: list[str]) -> list[int]:
    """Indices of ``texts``, best first by the reranker; ties keep the order
    they came in (the fused rank), so equal scores never reshuffle."""
    s = reranker.scores(query, texts)
    if len(s) != len(texts):
        raise RerankError(f"rerank scored {len(s)} of {len(texts)} candidates")
    if not all(math.isfinite(x) for x in s):
        # A NaN sorts anywhere; an order built on it is no order.
        raise RerankError("rerank gave a score that is not a finite number")
    return sorted(range(len(texts)), key=lambda i: (-s[i], i))
