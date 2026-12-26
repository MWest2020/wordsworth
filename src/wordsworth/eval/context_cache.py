# SPDX-License-Identifier: MIT
"""The model work behind the contextual-retrieval evaluation, cached and resumable.

Everything the scoring needs from a model is computed once and kept in one JSON
file per kind under CACHE, keyed by file name: a dropped run resumes where it
stopped, and the scoring itself (`woo_context_eval.py score`) needs no model
except the reranker. On a CPU-only host this is hours of work, so the order
puts the cheap, most telling parts first.

Read-only: it reads text files and calls local models; it writes only CACHE.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

from ..embedder import OllamaEmbedder
from ..passage_context import (ContextError, ContextUnavailable, contextual,
                               document_prompt, passage_prompt)
from ..passages import split

#: In this order: what the production-shaped stage 1 needs (document vectors)
#: before the contextual vectors, and the per-passage sample (cost only) last.
STEPS = ("query_vectors", "doc_contexts", "passage_vectors", "doc_vectors",
         "ctx_passage_vectors", "passage_context_sample")
#: Passages whose per-passage context is generated, to state its cost.
SAMPLE = 12


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, file=sys.stderr, flush=True)


class Cache:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def load(self, name: str) -> dict:
        p = self.root / f"{name}.json"
        return json.loads(p.read_text()) if p.exists() else {}

    def save(self, name: str, data: dict) -> None:
        tmp = self.root / f"{name}.json.tmp"
        tmp.write_text(json.dumps(data))
        tmp.replace(self.root / f"{name}.json")


class _Embed:
    """`OllamaEmbedder` with the context window and threads pinned for the run."""

    def __init__(self, url: str, num_ctx: int, num_thread: int):
        self._e = OllamaEmbedder(url, "bge-m3", 1024)
        self._opts = {"num_ctx": num_ctx, "num_thread": num_thread}

    def one(self, text: str) -> list[float]:
        import urllib.request
        body = json.dumps({"model": "bge-m3", "prompt": text, "keep_alive": "30m",
                           "options": self._opts}).encode()
        req = urllib.request.Request(f"{self._e.url}/api/embeddings", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=1800) as resp:
            vec = json.loads(resp.read()).get("embedding")
        return _checked(vec)

    def whole(self, text: str) -> list[float]:
        """A whole document, cut to the context window by the server.

        The cluster's Ollama (0.6.8) cuts a long input to its window without a
        word; Ollama 0.32 on the agent host refuses one past its batch instead
        (17,483 tokens: HTTP 500). ``truncate`` with a batch as large as the
        window gives what the cluster gives: the vector of the first 4,096
        tokens."""
        import urllib.request
        ctx = self._opts["num_ctx"]
        body = json.dumps({"model": "bge-m3", "input": text, "truncate": True,
                           "keep_alive": "30m",
                           "options": {**self._opts, "num_batch": ctx}}).encode()
        req = urllib.request.Request(f"{self._e.url}/api/embed", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=1800) as resp:
            got = json.loads(resp.read()).get("embeddings") or [None]
        return _checked(got[0])


def _checked(vec) -> list[float]:
    """A vector, or an error: empty, all zero or not finite is no vector."""
    if not vec or not any(vec) or not all(math.isfinite(x) for x in vec):
        raise RuntimeError("empty, null or non-finite embedding")
    return [float(x) for x in vec]


def _timed(store: dict, key: str, fn, costs: dict, kind: str):
    t = time.time()
    store[key] = fn()
    costs.setdefault(kind, []).append(round(time.time() - t, 2))


def prepare(texts: dict[str, str], queries: list[str], cache: Cache,
            writer, url: str, num_thread: int = 2, steps=STEPS) -> None:
    """Run ``steps`` (a subset of `STEPS`, in that order). Two runs may share
    a cache only with disjoint steps: each step writes its own files, its
    costs included (``costs_<step>``)."""
    unknown = set(steps) - set(STEPS)
    if unknown:
        raise ValueError(f"unknown steps: {', '.join(sorted(unknown))}")
    emb = _Embed(url, 4096, num_thread)
    for step in [s for s in STEPS if s in steps]:
        contexts = cache.load("doc_contexts") if step == "ctx_passage_vectors" else {}
        if step == "ctx_passage_vectors" and not all(k in contexts for k in texts):
            # Run after doc_contexts has finished, never next to it: a missing
            # context is not a failed one.
            raise RuntimeError("doc_contexts is incomplete; finish it first")
        costs = cache.load(f"costs_{step}")
        data = cache.load(step)
        todo = [k for k in (queries if step == "query_vectors" else texts) if k not in data]
        if step == "passage_context_sample":
            todo = [] if data else ["sample"]
        log(f"{step}: {len(todo)} to do")
        for n, key in enumerate(todo, 1):
            if step == "query_vectors":
                _timed(data, key, lambda: emb.one(key), costs, step)
            elif step == "doc_contexts":
                try:
                    _timed(data, key, lambda: writer.write(document_prompt(texts[key])),
                           costs, step)
                except ContextUnavailable:
                    raise                          # the service, not the document: stop
                except ContextError as exc:      # counted, never an empty context
                    data[key] = {"error": str(exc)}
            elif step in ("passage_vectors", "ctx_passage_vectors"):
                ctx = contexts.get(key) if step.startswith("ctx") else None
                if step.startswith("ctx") and not isinstance(ctx, str):
                    continue                       # no context: not embedded, reported
                parts = [contextual(ctx, p) if ctx else p for p in split(texts[key])]
                _timed(data, key, lambda: [emb.one(p) for p in parts], costs, step)
            elif step == "doc_vectors":
                _timed(data, key, lambda: emb.whole(texts[key]), costs, step)
            else:
                data["sample"] = _sample(texts, writer, costs)
            cache.save(step, data)
            cache.save(f"costs_{step}", costs)
            if n % 10 == 0:
                log(f"  {step} {n}/{len(todo)}")


def _sample(texts: dict[str, str], writer, costs: dict) -> list[dict]:
    """Per-passage contexts for the first passages of the longest documents:
    enough to state what one costs, not enough to rank with."""
    out = []
    for key in sorted(texts, key=lambda k: (-len(texts[k]), k))[:3]:
        for p in split(texts[key])[:SAMPLE // 3]:
            t = time.time()
            try:
                ctx = writer.write(passage_prompt(texts[key], p))
                costs.setdefault("passage_context", []).append(round(time.time() - t, 2))
            except ContextUnavailable:
                raise
            except ContextError as exc:
                ctx = {"error": str(exc)}
            out.append({"file": key, "context": ctx})
    return out
