# SPDX-License-Identifier: MIT
"""Aggregates for the contextual-retrieval evaluation (`context_score`)."""
from __future__ import annotations

import statistics

from .. import lexical
from .woo_collection import thirds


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
