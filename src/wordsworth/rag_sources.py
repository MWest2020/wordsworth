# SPDX-License-Identifier: MIT
"""Which sources `/ask` hands the model (change contextual-passages-and-rerank).

Three ways, chosen by settings that default to today's behaviour
(`ask_config`):

- **documents** (default): the top ``k`` hybrid hits, whole -- unchanged.
- **passages**: the top ``k`` passages of the first ``WORDSWORTH_ASK_WIDTH``
  hybrid hits (`ask_sources`), reranked by a cross-encoder when
  ``WORDSWORTH_RERANK`` is on.
- **whole dossier**: a request scoped to one dossier small enough for the
  token budget gets every document of it, and no retrieval at all.

Retrieval still decides; the generating model only reads what it is given.
"""
from __future__ import annotations

from . import ask_sources
from .ask_config import ask_settings
from .config import settings
from .embedder import Embedder
from .generator import Source
from .hybrid import hybrid_search
from .rerank import HttpReranker, Reranker
from .retry import retry_transient
from .search_index import SearchIndex

#: Characters per token of the local model (llama3.2) on Dutch text, to
#: estimate a dossier's size without a tokenizer call. Measured 2026-12-26 on
#: one Woo prompt: 5,444 characters were 1,896 tokens with the chat template,
#: about 2.9; rounded down so the estimate errs towards "too big".
CHARS_PER_TOKEN = 2.8
#: The generator's context window. `OllamaGenerator` sets no ``num_ctx``, so
#: Ollama's default applies: 4096 tokens, measured on 2026-10-03 in production
#: (change long-documents-rank-fairly: "3016 tokens of a 4096 context"). A
#: prompt past it is cut by Ollama without an error, so a dossier budget past
#: it (less the instructions and the answer) would be a silent truncation.
GENERATOR_CONTEXT = 4096
_RESERVED = 300           # the instructions around the sources
#: The most documents `documents_in` is asked for; a dossier that fills it may
#: hold more, and is then not "small".
_DOSSIER_LIMIT = 500


def whole_dossier(index: SearchIndex, only: list[str] | None,
                  budget: int) -> list[Source] | None:
    """Every document of the one scoped dossier, or None when the rule does
    not apply (off, no scope, several dossiers, empty, or too big)."""
    if budget <= 0 or only is None or len(only) != 1:
        return None
    ceiling = GENERATOR_CONTEXT - settings.llm_num_predict - _RESERVED
    if budget > ceiling:
        raise ValueError(f"WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS={budget} is past what the "
                         f"generator reads ({ceiling}); Ollama would cut the prompt silently")
    found = index.documents_in(only[0], limit=_DOSSIER_LIMIT)
    docs = sorted(found, key=lambda d: d.document_id)
    size = sum(len(d.text or "") for d in docs) / CHARS_PER_TOKEN
    if not docs or len(found) >= _DOSSIER_LIMIT or size > budget:
        return None
    return [Source(d.document_id, d.text or "") for d in docs]


def sources(query: str, index: SearchIndex, embedder: Embedder, k: int,
            only: list[str] | None = None,
            reranker: Reranker | None = None) -> list[Source]:
    whole = whole_dossier(index, only, ask_settings.whole_dossier_tokens)
    if whole is not None:
        return whole
    mode, rerank_on = ask_settings.sources, ask_settings.rerank
    if mode == "documents":
        if rerank_on:
            # Reranking reads passages; on whole documents the switch would do
            # nothing, and a switch that silently does nothing is a fallback.
            raise ValueError("WORDSWORTH_RERANK=on needs WORDSWORTH_ASK_SOURCES=passages")
        hits = hybrid_search(index, embedder, query, size=k, only=only)
        return [Source(h.document_id, h.text or "") for h in hits]
    width = ask_settings.width
    hits = hybrid_search(index, embedder, query, size=width, recall=max(50, width),
                         only=only)
    texts = {h.document_id: h.text or "" for h in hits}
    vectors = ask_sources.read_vectors(index, list(texts))
    missing = [d for d in texts if d not in vectors and texts[d].strip()]
    if missing:
        raise ask_sources.PassageMismatch(
            f"{len(missing)} document(s) without passage vectors; run wordsworth-backfill-passages")
    # The question's vector again: the embedder answers a repeated short text
    # from memory (`OllamaEmbedder.RECENT_MAX`), so this is not a second model call.
    query_vector = retry_transient(lambda: embedder.embed([query])[0],
                                   settings.retry_attempts, settings.retry_base_delay,
                                   what="query_embed")
    pool = ask_sources.from_texts(texts, vectors)
    ranked = ask_sources.fuse(pool, query, query_vector, max(k, ask_settings.rerank_candidates))
    if rerank_on:
        reranker = reranker or HttpReranker.from_config()
        ranked = ranked[:ask_settings.rerank_candidates]
    else:
        reranker = None
    chosen = ask_sources.choose(ranked, query, k, reranker)
    return [Source(d, text) for d, text in ask_sources.grouped(chosen)]
