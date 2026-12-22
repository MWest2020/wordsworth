"""Embedding seam. Local inference only (Ollama/bge-m3). A failed embedding is a
HARD error (EmbeddingError) — never a silent null-vector fallback (nulvector-gap).

The `DeterministicEmbedder` is a hashing embedder for tests: no model, no network,
reproducible, and semantically-ish (shared tokens -> shared dimensions) so kNN and
cosine behave meaningfully without a real model."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
import urllib.error
from collections import OrderedDict
import urllib.request
from typing import Protocol, runtime_checkable

from zeef.similarity import tokenize

from .concurrency import limiter
from .config import settings


def _stable_bucket(token: str, dim: int) -> int:
    return int.from_bytes(hashlib.md5(token.encode()).digest()[:4], "big") % dim


class EmbeddingError(Exception):
    """Raised when an embedding cannot be produced. Never return a null vector."""


class EmbeddingUnavailable(EmbeddingError):
    """The embedding service did not answer: unreachable, timed out, a 5xx, or
    a response cut off mid-read (an Ollama pod going away does exactly that).

    Transient, so bounded retry reaches another attempt -- with two Ollama
    instances behind one Service, likely the other one (hoge-beschikbaarheid
    3.2.1). Until 2026-09-26 every failure here was a plain `EmbeddingError`,
    which `retry.is_transient` read as permanent: one lost instance failed the
    document. An empty or malformed embedding stays `EmbeddingError`: asking
    the same model again does not fix it. Not a fallback either way -- after the
    retry budget the document still fails hard.
    """


@runtime_checkable
class Embedder(Protocol):
    dim: int
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaEmbedder:
    """Local Ollama embeddings (bge-m3 default). No cloud in the critical path."""

    #: A question is embedded twice per search page: once for the ranking
    #: (`hybrid.hybrid_search`) and once for the matching passage
    #: (`console_passage.annotate`). The same model gives the same vector for
    #: the same text, so the second call is answered from here. Only short
    #: texts (a question, not a document) and only successful embeddings are
    #: kept; a failure is raised every time, as before.
    RECENT_MAX = 32
    RECENT_MAX_CHARS = 1000

    #: How long Ollama keeps the embedding model loaded after a call (#621).
    #: Ollama's own default is five minutes; after a longer pause the next
    #: question paid the model load, 5-7 s measured on 2026-12-22 in
    #: production. Only the embedding model (1.2 GB) is kept; the generator
    #: is not touched. `WORDSWORTH_EMBED_KEEP_ALIVE` overrides it (Ollama's
    #: duration syntax, e.g. "5m"; "0" unloads at once).
    KEEP_ALIVE = os.environ.get("WORDSWORTH_EMBED_KEEP_ALIVE", "24h")

    def __init__(self, url: str, model: str, dim: int):
        self.url = url.rstrip("/")
        self.model = model
        self.dim = dim
        self._recent: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = threading.Lock()

    def _remembered(self, text: str) -> list[float] | None:
        with self._lock:
            vector = self._recent.get(text)
            if vector is not None:
                self._recent.move_to_end(text)
            return vector

    def _remember(self, text: str, vector: list[float]) -> None:
        if len(text) > self.RECENT_MAX_CHARS:
            return
        with self._lock:
            self._recent[text] = vector
            self._recent.move_to_end(text)
            while len(self._recent) > self.RECENT_MAX:
                self._recent.popitem(last=False)

    @classmethod
    def from_config(cls) -> "OllamaEmbedder":
        return cls(settings.ollama_url, settings.embedding_model, settings.embedding_dim)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            known = self._remembered(text)
            if known is not None:
                vectors.append(list(known))
                continue
            payload = json.dumps({"model": self.model, "prompt": text,
                                  "keep_alive": self.KEEP_ALIVE}).encode()
            req = urllib.request.Request(
                f"{self.url}/api/embeddings", data=payload,
                headers={"Content-Type": "application/json"},
            )
            try:
                # Bound concurrency to the Ollama backend (ADR-0001).
                with limiter("embed", settings.embed_concurrency), \
                        urllib.request.urlopen(req, timeout=120) as resp:
                    body = json.loads(resp.read())
            except urllib.error.HTTPError as exc:
                cls = EmbeddingUnavailable if exc.code >= 500 else EmbeddingError
                raise cls(f"ollama embed failed: HTTP {exc.code}") from exc
            except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
                raise EmbeddingUnavailable(f"ollama embed failed: {exc}") from exc
            except Exception as exc:  # a body that is not JSON: not the network
                raise EmbeddingError(f"ollama embed failed: {exc}") from exc
            vector = body.get("embedding")
            if not vector or not any(vector):
                raise EmbeddingError("ollama returned an empty/null embedding")
            vectors.append([float(x) for x in vector])
            self._remember(text, list(vectors[-1]))
        return vectors


class DeterministicEmbedder:
    """Hashing embedder for tests. Reproducible, non-null, no model or network."""

    def __init__(self, dim: int = 64):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vec = [0.0] * self.dim
            for token in tokenize(text):
                vec[_stable_bucket(token, self.dim)] += 1.0
            if not any(vec):
                raise EmbeddingError("no tokens to embed (would be a null vector)")
            vectors.append(vec)
        return vectors
