# SPDX-License-Identifier: MIT
"""Scoring for the contextual-retrieval evaluation (change contextual-passages-and-rerank).

Every configuration ranks the same pool of Woo documents for the same derived
queries (`woo_collection`), from the vectors and contexts in the cache
(`context_cache`). The passage configurations run the production code
(`ask_sources`): stage 1 takes ``WIDTH`` documents, as `/ask` would from the
index; stage 2 ranks their passages and keeps ``K`` for the model.

Per query: Recall@8 over documents (comparable with the document rankers),
whether a passage of the relevant document is among the ``K`` passages the
model would read (passage-level), whether stage 1 had the document at all
(the ceiling), and how many words the sources take.
"""
from __future__ import annotations

import statistics
import time

import numpy as np

from .. import ask_sources, lexical, summaries
from ..rag_sources import _PER_SOURCE, CHARS_PER_TOKEN, GENERATOR_CONTEXT
from ..rerank import HttpReranker
from ..rrf import fuse_ranked_ids
from .context_metrics import invented, summary
from .metrics import recall_at_k

#: Stage-1 documents (production default `WORDSWORTH_ASK_WIDTH`), passages
#: fused, passages to the model (Recall@8, the k this collection is read at).
WIDTH, CANDIDATES, K = 20, 150, 8


def _unit(rows):
    m = np.asarray(rows, dtype=np.float64)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


class Harness:
    def __init__(self, texts, cache):
        self.ids = sorted(texts)
        self.texts = texts
        self.qvec = cache.load("query_vectors")
        self.pvec = {k: v for k, v in cache.load("passage_vectors").items() if v}
        self.raw_cvec = {k: v for k, v in cache.load("ctx_passage_vectors").items() if v}
        self.dvec = cache.load("doc_vectors")
        # `summaries.clean` again on load: it is what `passage_context.parse`
        # applies now, and it is idempotent.
        self.llm = {k: c for k, v in cache.load("doc_contexts").items()
                    if k in texts and isinstance(v, str) and (c := summaries.clean(v))}
        # Contextual vectors for every document with a context, or none at all:
        # a partial set would rank some documents by one rule and some by
        # another. A document whose context failed (`context_errors`) is
        # matched by its bare passages, and its bare vectors are then exactly
        # the vectors of what is matched -- reported, not hidden.
        complete = bool(self.llm) and all(k in self.raw_cvec for k in self.llm)
        self.cvec = ({**{k: v for k, v in self.pvec.items() if k not in self.llm},
                      **{k: self.raw_cvec[k] for k in self.llm}} if complete else {})
        # The zero-model baseline: the document's extractive summary, its first
        # lines that say something, quoted (`summaries.extractive`).
        self.extract = {k: e for k, t in texts.items() if (e := summaries.extractive(t))}
        self.doc_pool = lexical.Pool([texts[i] for i in self.ids])

    def bm25(self, q, limit=None):
        return [self.ids[i] for i in self.doc_pool.ranked(q, limit)]

    def knn_docs(self, q, vectors, limit):
        """Documents by cosine; a document with passage vectors by its best one."""
        qv = np.asarray(self.qvec[q], dtype=np.float64)
        qv /= np.linalg.norm(qv)
        best = {}
        for d in self.ids:
            v = vectors.get(d)
            if v:
                rows = v if isinstance(v[0], list) else [v]
                best[d] = float((_unit(rows) @ qv).max())
        return sorted(best, key=lambda d: (-best[d], d))[:limit]

    def hybrid(self, q, vectors, size=50, recall=50):
        """The index's recall stage: RRF of BM25 and kNN read ``recall`` deep,
        the first ``size`` kept (`hybrid_search(size=, recall=)`)."""
        return fuse_ranked_ids([self.bm25(q, recall),
                                self.knn_docs(q, vectors, recall)])[:recall][:size]

    def passages(self, q, contexts, vectors, reranker=None, candidates=CANDIDATES):
        """Stage 1 as production runs it (document kNN, `WIDTH` documents),
        then the production passage stage over those documents only."""
        t0 = time.perf_counter()
        stage1 = self.hybrid(q, self.dvec, size=WIDTH, recall=max(50, WIDTH))
        pool = ask_sources.from_texts({d: self.texts[d] for d in stage1},
                                      {d: vectors[d] for d in stage1 if d in vectors},
                                      contexts)
        ranked = ask_sources.fuse(pool, q, self.qvec[q], CANDIDATES)
        t1 = time.perf_counter()
        chosen = ask_sources.choose(ranked[:candidates], q, K, reranker)
        t2 = time.perf_counter()
        order = ask_sources.documents(chosen + [p for p in ranked if p not in chosen])
        order += [d for d in stage1 if d not in order]
        return {"ranking": order, "model_docs": set(ask_sources.documents(chosen)),
                "stage1": set(stage1), "words": sum(len(p.text.split()) for p in chosen),
                "docs": len(ask_sources.documents(chosen)),
                "retrieve_s": t1 - t0, "rerank_s": t2 - t1}


_TEXTS: dict[str, str] = {}


def _words(ranking):
    """Words of the top-K whole documents: what `/ask` reads by default."""
    return sum(len(_TEXTS[d].split()) for d in ranking[:K])


def in_window(ranking) -> set[str]:
    """Of the top-K whole documents, those with any text inside the window.

    Ollama cuts a prompt longer than its window by keeping its first few
    tokens and its *end* (llama.cpp's ``n_keep``; seen in the agent host's log
    as ``n_keep = 4``), so the sources that survive are the last ones, and the
    instructions before them go. An estimate: tokens as characters / 2.8 plus
    the per-source overhead (`rag_sources`), the window the generator's."""
    room, kept = GENERATOR_CONTEXT, set()
    for d in reversed(ranking[:K]):
        if room <= 0:
            break
        kept.add(d)
        room -= len(_TEXTS[d]) / CHARS_PER_TOKEN + _PER_SOURCE
    return kept


def _run(fn, queries, lengths):
    rows = []
    for qid, (q, rel) in queries.items():
        r = fn(q)
        r = r if isinstance(r, dict) else {"ranking": r}
        qrels = {d: 1 for d in rel}
        rows.append({"qid": qid, "rel": rel,
                     "recall@8": recall_at_k(r["ranking"], qrels, 8),
                     "passage@8": (len(rel & r["model_docs"]) / len(rel)) if "model_docs" in r else None,
                     "window@8": (None if "model_docs" in r
                                  else len(rel & in_window(r["ranking"])) / len(rel)),
                     "stage1": (len(rel & r["stage1"]) / len(rel)) if "stage1" in r else None,
                     "words": r.get("words") if "words" in r else _words(r["ranking"]),
                     "docs": r.get("docs"), "retrieve_s": r.get("retrieve_s"),
                     "rerank_s": r.get("rerank_s") if r.get("rerank_s", 0) > 0.001 else None})
    return summary(rows, lengths)


def _costs(cache) -> dict[str, list[float]]:
    """Seconds per model call, by kind, from every ``costs*`` file."""
    out: dict[str, list[float]] = {}
    for path in sorted(cache.root.glob("costs*.json")):
        for kind, values in cache.load(path.stem).items():
            out.setdefault(kind, []).extend(values)
    return out


def report(texts, queries, lengths, info, cache, args):
    h = Harness(texts, cache)
    out = {"collection": {k: v for k, v in info.items() if k != "unmatched"},
           "settings": {"width": WIDTH, "candidates": CANDIDATES, "k": K},
           "cache": {"passage_vectors": len(h.pvec), "ctx_passage_vectors": len(h.raw_cvec),
                     "doc_contexts": len(h.llm), "doc_vectors": len(h.dvec)},
           "costs_s": {k: {"n": len(v), "median": round(statistics.median(v), 1),
                           "p95": round(sorted(v)[int(0.95 * (len(v) - 1))], 1)}
                       for k, v in _costs(cache).items() if v},
           "invented_terms": invented(h.llm, texts),
           "context_errors": sum(1 for v in cache.load("doc_contexts").values()
                                 if not isinstance(v, str))}
    _TEXTS.update(texts)
    configs = {"bm25 documents (reference)": lambda q: h.bm25(q)}
    whole = len(h.dvec) == len(texts)
    if whole:
        configs["hybrid rrf, document kNN (production)"] = lambda q: h.hybrid(q, h.dvec)
    if len(h.pvec) == len(texts):
        configs["hybrid rrf, passage kNN (candidate 2a)"] = lambda q: h.hybrid(q, h.pvec)
    if whole and len(h.pvec) == len(texts):
        configs["passages, no context"] = lambda q: h.passages(q, None, h.pvec)
        configs["passages, extractive summary as context"] = lambda q: h.passages(
            q, h.extract, h.pvec)
        if h.llm:
            configs["passages, LLM context in BM25 only"] = lambda q: h.passages(
                q, h.llm, h.pvec)
        if h.cvec:
            configs["passages, LLM context in BM25 and kNN"] = lambda q: h.passages(
                q, h.llm, h.cvec)
        if args.rerank_url:
            rr = HttpReranker(args.rerank_url, max_words=args.rerank_words)
            if args.rerank_context and not h.cvec:
                raise SystemExit("--rerank-context needs a context and contextual "
                                 "vectors for every document")
            ctx, vec = (h.llm, h.cvec) if args.rerank_context else (None, h.pvec)
            configs[f"rerank top {args.rerank_candidates}, {args.rerank_words or 'all'} words"
                    f"{', LLM context' if args.rerank_context else ''}"] = (
                lambda q: h.passages(q, ctx, vec, rr, args.rerank_candidates))
    if args.only_rerank:
        configs = {n: f for n, f in configs.items() if n.startswith("rerank")}
    for name, fn in configs.items():
        out[name] = _run(fn, queries, lengths)
    return out
