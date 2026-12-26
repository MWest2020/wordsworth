# Proposal: contextual passages and rerank

## Why

The answer `/ask` gives can only be as good as the text that reaches the
model, and today the middle and long documents mostly do not reach it. Measured
on 2026-10-05 on the Woo collection (116 known-item questions, Recall@8 by
length third), the production ranking finds 0.731 / 0.355 / 0.400 against BM25
alone at 0.615 / 0.793 / 0.686. Passage kNN closed part of the gap (0.538 /
0.387 / 0.514) but flipped the bias towards long documents, so it is not used
(change `long-documents-rank-fairly`).

And when a long document does rank, `/ask` hands the model its *whole* text:
five long documents are far more than the 4,096 tokens the generator reads, and
Ollama cuts a prompt that is too long without an error.

Anthropic's contextual-retrieval study (2024) names three steps that each
lowered the share of right chunks missing from the top 20, and one rule for
small sets:

1. **Context per chunk.** A passage like "de kosten stijgen met 3%" names no
   project and no year. A short model-written context in front of each passage,
   in both the keyword and the vector index, cut misses most.
2. **Keyword and meaning together.** wordsworth already does this (BM25 + kNN,
   RRF); with context in both halves the study cut misses further.
3. **Retrieve wide, then rerank.** Take 150 candidates, rerank with a
   cross-encoder, hand the top 20 to the model.
4. **A small set goes in whole.** Below about 200,000 tokens the study says to
   skip retrieval and put everything in the prompt.

Those numbers are Anthropic's, on English corpora, with a large cloud model
writing the context and a cloud reranker. wordsworth runs neither: everything
here is local and on CPU. So this change measures each step on our own
collection, with local models, before any of it can be switched on.

## What Changes

All of it behind settings, **default off** (`ask_config.py`). Nothing changes
for production until the measurement says so and Mark switches it on.

- **Passages as sources** (`WORDSWORTH_ASK_SOURCES=passages`). `/ask` takes
  the first `WORDSWORTH_ASK_WIDTH` (20) documents of today's hybrid search,
  ranks *their passages* (BM25 in process and cosine against the stored
  passage vectors, fused by RRF), and hands the model the best `k`, grouped per
  document. Eight passages fit the generator's window; eight long documents
  do not.
- **Retrieve wide, rerank** (`WORDSWORTH_RERANK=on`, needs passage sources).
  The top `WORDSWORTH_RERANK_CANDIDATES` fused passages are scored by a local
  cross-encoder (`bge-reranker-v2-m3`, Apache-2.0, served by llama.cpp's
  `llama-server --reranking`, MIT) over HTTP. The number of candidates and the
  words read per candidate are the cost knobs, and both are measured. A
  reranker that cannot answer is a hard error, never the fused order passed on
  as reranked; rerank without passage sources is refused, not ignored.
- **Contextual passages** (measured offline in this change; stored in
  production only if the measurement says so). A local Ollama model
  (`llama3.2:3b`, already pinned in the cluster) writes one or two sentences
  saying what the document is -- kind, decision or subject, organisation, date
  -- from the document's own de-identified text only. Pseudonym tokens are
  taken out *after* generation (`summaries.clean`), as for a summary. The
  context is prepended to the passage for its keyword match and its embedding.
  The zero-model baseline is the document's extractive summary
  (`summaries.extractive`): if it does as well, no model is needed.
- **Small dossiers whole** (`WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS`, default 0).
  `/ask` scoped to one dossier whose estimated size fits the budget reads every
  document of it. The budget may not exceed what the generator reads (4,096
  tokens less the answer and the instructions): past that Ollama truncates
  silently, so a larger setting is refused.
- **`/ask` takes an optional `dossier`**, resolved as `/search` resolves its
  value; leaving it out keeps today's unscoped `/ask`.
- **Passage-level recall in the evaluation**: whether a passage of the relevant
  document is among the passages the model reads, whether stage 1 held the
  document at all, the size of the sources, and how many documents the eight
  passages come from.
- **An offline evaluation** (`scripts/eval/woo_context_eval.py`) that runs
  every configuration on the same 194 Woo documents, read-only, with local
  models, BM25 alone included as the reference.

## Success criteria (measured on the derived Woo collection, in one harness)

The harness has 194 documents and no other dossiers, so its absolute numbers
are higher than the production index's and are compared only with each other.

1. **Middle and long thirds** (90 single-document known items): what reaches
   the model -- `passage@8` for a passage configuration, `Recall@8` for a
   document one -- at least BM25 alone's `Recall@8`.
2. **Short third** at least 0.70 *and* not more than 0.05 below the production
   configuration in the same harness.
3. **No flooding**: Recall@8 on the 7 decision queries (many relevant documents
   each) not below the production configuration's.
4. **Latency**: the rerank stage at most 15 s median and 30 s p95 on two CPU
   threads (the cluster's Ollama pods have two).
5. **Ingest cost** stated per document (median and p95 CPU seconds, two
   threads); a context kind is proposed for production only if a backfill of
   the production corpus (415 live documents on 22 Dec 2026) fits in 8 hours
   on one Ollama instance.
6. **Contexts that are true**: at most 1 in 10 hand-read contexts states
   something its document does not support. The share of context words that
   do not occur in the document is reported next to it.

A configuration that misses a criterion is reported with its numbers, not
quietly dropped and not quietly enabled.

## Capabilities

### New Capabilities

- `contextual-passages`: the per-passage context, what it may see, the
  post-generation token filter, and that it stays off until measured.

### Modified Capabilities

- `hybrid-search`: a local cross-encoder may decide the order of the passages
  that become `/ask` sources, behind a setting; "no LLM scoring" is made
  precise (no generative model decides the order).
- `rag`: the sources may be passages rather than whole documents, and a small
  scoped dossier may be read whole; `/ask` gains an optional dossier scope.
- `evaluation`: passage-level recall, source size and documents per answer are
  reported per length third.

## Impact

- Code: new `ask_config.py`, `ask_sources.py`, `rag_sources.py`, `lexical.py`,
  `rerank.py`, `passage_context.py`; `rag.ask` and `/ask` gain the scope; new
  `eval/context_cache.py`, `eval/context_score.py`,
  `scripts/eval/woo_context_eval.py`; `woo_collection.build_from` so the
  collection can be built without a database. `config.py` (469 lines) and
  `api.py` are not grown beyond the `/ask` parameter.
- Not built yet (tasks, section 5): storage of contexts in production. If it
  comes, a context is content derived from a document: deleted with it,
  regenerated when it is re-anonymised, and never append-only.
- Services: a reranker service in the cluster is needed before
  `WORDSWORTH_RERANK` can be on. Not deployed by this change.
- Models and licences: `bge-reranker-v2-m3` Q8_0 GGUF (conversion by gpustack,
  Apache-2.0 per its model card), pinned by sha256
  `a43c7c9b11a4c1517e5bf95151960e1621d1b72f7a493364b01e386cf1aaa1d3`;
  `llama-server` from llama.cpp (MIT), run as a service, not linked.
  `llama3.2:3b` is under the Llama 3.2 Community License (not OSI) and already
  runs in the cluster as the generator; it is not linked either.
- Production: unchanged. No digest bump, no setting turned on. The change is
  applied (default-off code merged) but **not archived**: the specs in
  `openspec/specs/` change only on archive, after Mark's decision.

## Open questions for Mark

1. **Model-written text in the keyword match.** A context is text an LLM wrote,
   and it changes what BM25 matches. The spec says the LLM advises and the
   deterministic part decides; a context is advice that ends up inside the
   evidence. Default: measure, keep off in production.
2. **A cross-encoder decides the order of the sources.** It is deterministic
   and not generative, but it is a model scoring relevance. Default: allowed
   behind the setting, off in production.
3. **`/ask` without a dossier searches every dossier**, where `/search` and
   `/hybrid` refuse a missing scope. Pre-existing; this change only adds the
   optional scope. Default: leave as is, raise separately.

## Decisions (Mark, 2026-12-26, wordsworth #652)

"Alles advies goed." Every recommendation of task 4.5 was accepted:

1. **No model-written contexts** in the keyword match or the embeddings. They
   did not help and were often wrong (6 of 10 by hand). The writer stays for
   offline evaluation; the spec forbids its use for ranking.
2. **No cross-encoder rerank** on this CPU. `WORDSWORTH_RERANK` stays off; the
   code stays behind the switch.
3. **`/ask` requires a dossier scope** like `/search` and `/hybrid`, as a
   separate change (`ask-requires-dossier`).
4. **Passage sources on in production**, after checking the truncation on the
   cluster's Ollama 0.6.8 (#653), together with a fix that fits `/ask`'s
   prompt to the window (change `ask-fits-the-window`).

So the change is archived with those decisions in its specs. What it set out to
measure is in `docs/explanation/lessons-contextual-retrieval.md`.
