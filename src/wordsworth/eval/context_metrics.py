# SPDX-License-Identifier: MIT
"""Aggregates for the contextual-retrieval evaluation (`context_score`)."""
from __future__ import annotations

import statistics

from .. import lexical
from ..config import settings
from ..ask_config import ask_settings
from ..rag_sources import _PER_SOURCE, CHARS_PER_TOKEN
from .woo_collection import thirds


def tokens(text: str) -> float:
    """Estimated generator tokens (`rag_sources.CHARS_PER_TOKEN`)."""
    return len(text) / CHARS_PER_TOKEN


def in_window(sources: list[tuple[str, str]], question: str) -> set[str]:
    """The documents of ``sources`` whose id line survives the window.

    Ollama cuts a prompt longer than its window by keeping its first few
    tokens and its *end* (seen on the agent host: a 700-token prompt at
    ``num_ctx`` 256 was evaluated as 130 tokens and its first sentence was
    gone), so what survives is the question and the last sources, and the
    instructions and the first sources go. A source counts when its
    ``[id]`` line is inside: without it the model cannot cite it. An
    estimate: tokens as characters / `CHARS_PER_TOKEN`, the window less the answer
    (``WORDSWORTH_LLM_NUM_PREDICT``) and the question."""
    room = ask_settings.num_ctx - settings.llm_num_predict - tokens(question) - _PER_SOURCE
    kept: set[str] = set()
    for doc_id, text in reversed(sources):
        room -= tokens(text)
        if room < _PER_SOURCE:
            break
        kept.add(doc_id)
        room -= _PER_SOURCE
    return kept


def summary(rows, lengths):
    third = thirds(lengths)
    groups = {"known-item": [r for r in rows if r["qid"].startswith("K")],
              "decision": [r for r in rows if r["qid"].startswith("D")]}
    for t in ("short", "middle", "long"):
        groups[f"known-item {t}"] = [r for r in rows if r["qid"].startswith("K")
                                     and len(r["rel"]) == 1 and third[next(iter(r["rel"]))] == t]
    out = {}
    for name, rs in groups.items():
        out[name] = {"n": len(rs)}
        for key in ("recall@8", "passage@8", "window@8", "stage1", "words", "docs"):
            vals = [r[key] for r in rs if r.get(key) is not None]
            out[name][key] = round(statistics.mean(vals), 3) if vals else None
    for key in ("retrieve_s", "rerank_s"):
        vals = sorted(r[key] for r in rows if r.get(key) is not None)
        if vals:
            out[key] = {"median": round(statistics.median(vals), 2),
                        "p95": round(vals[int(0.95 * (len(vals) - 1))], 2)}
    return out


def invented(contexts: dict[str, str], texts: dict[str, str]) -> dict:
    """Share of each context's content words (four letters or more) that do
    not occur in its document's folded text: words the model brought in."""
    shares = []
    for key, ctx in contexts.items():
        words = [w for w in lexical.terms(ctx) if len(w) >= 4]
        body = " ".join(lexical.terms(texts[key]))
        if words:
            shares.append(sum(w not in body for w in words) / len(words))
    return {"contexts": len(shares),
            "mean_share_invented": round(statistics.mean(shares), 3) if shares else None,
            "with_any_invented": sum(s > 0 for s in shares)}
