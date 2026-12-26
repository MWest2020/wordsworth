# Design: contextual-passages-and-rerank

## Context

- Search is BM25 + kNN in OpenSearch, fused by RRF (`opensearch_index.py`,
  `hybrid.py`). The kNN half compares the question with one vector per whole
  document (`WORDSWORTH_HYBRID_KNN=document`); passage vectors (200-word
  windows every 150 words, `passages.py`) are in the index as a nested field
  and used only by the console's "why this matched".
- `/ask` (`rag.py`) takes the top `k` (default 5) hybrid hits and hands the
  model the *whole* de-identified text of each. The model is `llama3.2:3b` on
  Ollama, CPU only, two pods of at most 2 CPU each, reading at most 4,096
  tokens (`OllamaGenerator` sets no `num_ctx`).
- The agent host has no OpenSearch, and this change does not need one: the
  evaluation runs offline, against text files.

## Decision 1 — measure first, build what wins; apply, do not archive

The same rule as `long-documents-rank-fairly`: every step is measured on the
Woo collection before it can be switched on, and the success criteria in the
proposal decide. Everything ships behind settings that default to off.

Built in this change is the query side, which costs nothing until switched on:
passage sources (`ask_sources.py`, `rag_sources.py`), the rerank seam
(`rerank.py`), the small-dossier rule, and the context writer
(`passage_context.py`) that the evaluation runs. Storing contexts in
production (a table, the backfill, deletion and re-anonymisation) is **not**
built until the measurement shows contexts are worth their ingest cost: it is
the expensive half, and building it first would be building on a hope.

The change is applied -- default-off code on `main` -- and not archived. The
promises in `openspec/specs/` change on archive, and archive waits for Mark's
answer to the open questions in the proposal.

## Decision 2 — the offline harness, and how it differs from production

`scripts/eval/woo_context_eval.py` runs every configuration on the 200 Woo
documents of meting 01 (`herkomst.jsonl`), fetched again from their public
source and extracted with the production extractor (`pdf_text.positioned_text`).
194 have text; the 6 scans have none and were unlinked in the production
measurement too. The collection is the same derived one, built by the same code
(`woo_collection.build_from`): 116 known-item queries (90 with one document,
which are the ones split into thirds), 7 decision queries.

Stage 1 of every passage configuration is production's: RRF of BM25 and
*document* kNN, `WIDTH` = 20 documents (the `WORDSWORTH_ASK_WIDTH` default).
Stage 2 is the production code (`ask_sources`), with its inverse document
frequency over the passages of those 20 documents, as production computes it.

Deviations, stated so the numbers are read right:

- **194 documents, no other dossiers.** The production index has several
  hundred more, so every absolute number here is higher. Configurations are
  compared with each other, and BM25 alone is measured in the same run as the
  reference the criteria use.
- **Text, not de-identified text.** These are published documents, already
  redacted by their publisher; the production index holds the same text with
  pseudonym tokens (and over-redactions) in it. How tokens change a context is
  therefore not measured here; the post-generation filter is tested instead.
- **BM25 in process** (`lexical.py`), with the index's two fields and boost but
  no Dutch stemmer.
- **Ollama 0.32 on the agent host**, not 0.6.8 as in the cluster; the bge-m3
  model digest is the pinned one (`790764642607`).

What is measured is what is built: the passage configurations run
`ask_sources` and `rerank`, and the contexts are written by `passage_context`.

## Decision 3 — what the context model sees, and what comes out

The document's own text, head first (`HEAD_CHARS` = 1200 characters), and for
a per-passage context the passage. Never the file name, the dossier title or
the decision page: those are not part of the document, and on this collection
they *are* the queries, so a context written from them would let the
evaluation grade itself.

What comes out goes through `summaries.clean` before anything else sees it:
tokens like `[PERSOON:3fa9c2d1]` and their bare ids are removed, because a
token the model invents resolves to someone outside the document (the
`samenvattingen` rule). The prompt asks for no tokens; the filter is the
guarantee, and the test is on the filter.

Pitfall, named: the context is model-written text that ends up in the keyword
match. A model that names the wrong organisation adds a term the document does
not contain, and BM25 will match it. The evaluation reports the share of each
context's content words that do not occur in its document, and ten contexts
are read by hand against their document. The hand-read notes record the kind
of error, never a name from the document.

Kinds measured:

| kind | model calls | what it adds |
|---|---|---|
| none | 0 | the bare passage |
| extractive summary | 0 | the document's first lines that say something, quoted (`summaries.extractive`) |
| LLM, per document | 1 per document | one context, prepended to every passage |
| LLM, per passage | 1 per passage | the study's shape; cost sampled only (Decision 5) |

Per-passage contexts are not scored for recall: at the measured cost (Decision
5) they are a day of CPU for this corpus, and a week for production's. The
per-document kind bounds what a context can add; if it adds nothing, the
per-passage kind is not worth that week.

## Decision 4 — passages as sources

`/ask` with `WORDSWORTH_ASK_SOURCES=passages`:

1. **Stage 1, documents.** The existing hybrid search, `WIDTH` documents.
2. **Stage 2, passages.** Their texts are cut by the production rule; each
   passage gets its stored vector (`passages_of`, at most 10 ids per read). A
   document without stored vectors, or with another count than its split, is a
   `PassageMismatch`: never ranked by part of its passages, never by BM25 alone
   without saying so. The passages are ranked by BM25 in process (`lexical`)
   and by cosine, fused by RRF.
3. **Rerank** (`WORDSWORTH_RERANK=on`): the top `WORDSWORTH_RERANK_CANDIDATES`
   are scored by the cross-encoder; a failure raises. With
   `WORDSWORTH_ASK_SOURCES=documents` the switch is refused (`ValueError`):
   reranking reads passages, and a switch that does nothing is a fallback.
4. The top `k` passages are the sources, grouped per document in document
   order, so the guard still verifies citations against document ids.

Why in process and not in the index: the index ranks documents, and nested
passage text with its own analyzers is a reindex of the corpus for a mechanism
not yet shown to help. The pool is twenty documents.

## Decision 5 — CPU is the constraint, measured

Measured on the agent host (Intel i7-10510U, 4 vCPU in an LXC shared with
other work, load 4-10), 26 Dec 2026:

| work | measured |
|---|---|
| bge-m3, one 200-word passage | 8-20 s (about 35-40 tokens/s) |
| cross-encoder (bge-reranker-v2-m3 Q8_0), one passage | about 8.5 s (about 40 tokens/s) |
| llama3.2:3b prefill / generation | 6-8 / 0.7-2.3 tokens/s |
| LLM context per document (1,200-character head) | median about 33 s (first 12) |

At those rates the study's numbers do not transfer: reranking 150 whole
passages is about 20 minutes per question. So the measurement varies the two
knobs that set the cost -- the number of rerank candidates and the words read
per candidate (`WORDSWORTH_RERANK_MAX_WORDS`) -- and reports latency next to
recall. The final numbers are in tasks.md, section 4.

## Decision 6 — a small dossier read whole

With `WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS` > 0 and `/ask` scoped to exactly
one dossier, the dossier's documents are the sources when their estimated
tokens (characters / 2.8: one Woo prompt of 5,444 characters was 1,896
llama3.2 tokens, 26 Dec) fit the budget. Above it, retrieval as usual;
`dossier=alle` and several dossiers never read whole.

The budget is the *usable* context, and the generator reads 4,096 tokens: a
budget above 4,096 less the answer (`WORDSWORTH_LLM_NUM_PREDICT`) and the
instructions is refused, because Ollama would cut the prompt without an error.
The study's 200,000 tokens is a cloud model's window; here it is about 3,300,
and at 6-8 tokens/s of prefill even that takes minutes before the first word.

`/ask` today takes no dossier scope at all (it searches every dossier, where
`/search` and `/hybrid` require one). The optional `dossier` parameter narrows;
leaving it out is unchanged. Whether `/ask` should require a scope like the
other two is a separate question for Mark, not changed here.

## Decision 7 — passage-level recall

- `recall@8`: the documents in the order of their best passage, top 8 --
  comparable with a document ranker.
- `passage@8`: a passage of the relevant document is among the `K` = 8
  passages the model reads. This is what the criteria use for a passage
  configuration: a document that ranks but does not reach the model has not
  helped the answer.
- `stage1`: stage 1 held the relevant document at all (the ceiling).
- `words` and `docs`: the size of the sources and how many documents the
  passages came from (flooding shows as a low `docs`).

The known-item collection has a gold document, not a gold passage: if the
cover page of the right document is what reaches the model, `passage@8`
counts it. Known-item queries are file-name words, which a cover page tends to
repeat, so this favours any context built from the head. A collection with
gold passages deep in long documents (the synthetic long corpus plants
sentences on page 20 and later) is the step after this one.

## Risks

- **Hallucinated context** (Decision 3): measured, and reason enough to keep
  contexts off in production until Mark has seen the numbers.
- **Payload**: passage vectors are about 20 kB each; stage 2 over 20 long
  documents can read megabytes per question. Logged by `passage_reads`.
- **Latency**: the rerank stage on CPU (Decision 5).
- **Overlap**: neighbouring passages share 50 words; two adjacent passages in
  the sources repeat them.
