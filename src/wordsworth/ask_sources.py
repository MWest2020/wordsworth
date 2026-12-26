# SPDX-License-Identifier: MIT
"""The sources of `/ask` as passages (change contextual-passages-and-rerank).

Today `/ask` hands the model the whole text of its top documents. A long
document then costs most of the model's context and the passage that answers
can sit past where the model reads. Here the documents the hybrid search found
are cut into their passages (the production rule, `passages.split`), the
passages are ranked against the question -- BM25 in process and cosine against
the stored passage vectors, fused by RRF -- optionally reranked by a
cross-encoder, and the best ``k`` passages become the sources, grouped per
document so a citation still names a document.

No silent fallbacks: a document whose stored passage vectors do not match its
text (another count: they were made from another version of it) is a
`PassageMismatch`, never ranked by the passages that happen to line up; a
reranker that fails raises.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from zeef.similarity import cosine

from . import lexical
from .passage_reads import MAX_IDS
from .passages import split
from .rerank import Reranker, rerank
from .rrf import fuse_ranked_ids


class PassageMismatch(RuntimeError):
    """Stored passage vectors and the document's text disagree."""


@dataclass
class Passage:
    document_id: str
    number: int               # position in the document, from 0
    text: str                 # the passage as `passages.split` gives it
    match_text: str           # what is matched and reranked: context + passage
    vector: list[float] | None = None


def from_texts(texts: dict[str, str], vectors: dict[str, list[list[float]]] | None,
               contexts: dict[str, str] | None = None) -> list[Passage]:
    """Every passage of every text, paired with its stored vector.

    ``vectors`` None ranks by BM25 alone, said by the caller; a mapping must
    hold every document that has passages, with one vector per passage."""
    out: list[Passage] = []
    for doc_id, text in texts.items():
        parts = split(text or "")
        vecs = None if vectors is None else vectors.get(doc_id)
        if vectors is not None and parts and (vecs is None or len(vecs) != len(parts)):
            raise PassageMismatch(f"{len(vecs or [])} stored passages for "
                                  f"{len(parts)} in the text")
        for v in vecs or ():
            if not v or not any(v) or not all(math.isfinite(x) for x in v):
                raise PassageMismatch("an empty, null or non-finite stored passage vector")
        ctx = (contexts or {}).get(doc_id)
        for n, p in enumerate(parts):
            out.append(Passage(doc_id, n, p, f"{ctx}\n\n{p}" if ctx else p,
                               vecs[n] if vecs is not None else None))
    return out


def read_vectors(index, ids: list[str]) -> dict[str, list[list[float]]]:
    """`SearchIndex.passages_of`, in reads of at most `MAX_IDS` ids."""
    out: dict[str, list[list[float]]] = {}
    for start in range(0, len(ids), MAX_IDS):
        out.update(index.passages_of(ids[start:start + MAX_IDS]))
    return out


def fuse(passages: list[Passage], query: str, query_vector: list[float] | None,
         limit: int) -> list[Passage]:
    """The pool's passages, best first by RRF of BM25 and cosine; at most ``limit``."""
    lex = lexical.Pool([p.match_text for p in passages]).ranked(query, limit)
    lists = [[str(i) for i in lex]]
    if query_vector is not None:
        # A passage without a vector would be ranked by BM25 alone next to
        # passages ranked by both: `from_texts` with vectors never makes one.
        if any(p.vector is None for p in passages):
            raise PassageMismatch("a passage without a vector in a vector ranking")
        sims = [cosine(query_vector, p.vector) for p in passages]
        order = sorted(range(len(passages)), key=lambda i: (-sims[i], i))
        lists.append([str(i) for i in order[:limit]])
    return [passages[int(i)] for i in fuse_ranked_ids(lists)[:limit]]


def choose(ranked: list[Passage], query: str, k: int,
           reranker: Reranker | None = None) -> list[Passage]:
    """The ``k`` passages that go to the model: the fused order, or the
    reranker's order over all of ``ranked`` when a reranker is given."""
    if reranker is not None:
        ranked = [ranked[i] for i in rerank(reranker, query, [p.match_text for p in ranked])]
    return ranked[:k]


def documents(passages: list[Passage]) -> list[str]:
    """Document ids in the order of their best passage."""
    seen: list[str] = []
    for p in passages:
        if p.document_id not in seen:
            seen.append(p.document_id)
    return seen


def grouped(passages: list[Passage]) -> list[tuple[str, str]]:
    """(document id, text) per document, its passages in document order."""
    out = []
    for doc_id in documents(passages):
        mine = sorted((p for p in passages if p.document_id == doc_id), key=lambda p: p.number)
        out.append((doc_id, "\n[...]\n".join(p.text for p in mine)))
    return out
