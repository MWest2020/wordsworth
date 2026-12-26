## MODIFIED Requirements

### Requirement: Retrieval decides the sources

The candidate sources for an answer SHALL be chosen by deterministic retrieval,
not by the generating model. The model SHALL receive only those sources and SHALL
be instructed to answer from them.

By default (`WORDSWORTH_ASK_SOURCES=documents`) the sources are the top-k hybrid
search hits, whole. With `WORDSWORTH_ASK_SOURCES=passages` they are the top-k
passages of the hybrid hits, ranked by BM25 and cosine fused by RRF (and by the
cross-encoder when `WORDSWORTH_RERANK` is on), grouped per document. A document
whose stored passage vectors do not match its text SHALL be an error, never
ranked by part of its passages.

With `WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS` above zero and the request scoped to
exactly one dossier whose estimated size fits that budget, the sources are every
document of that dossier. A budget larger than the generator reads (its context
window less the answer and the instructions) SHALL be refused, because the
local model would truncate the prompt without an error.

#### Scenario: Sources come from hybrid retrieval

- **WHEN** an ask request is served with the default settings
- **THEN** the sources passed to the generator are exactly the top-k hybrid
  search hits for the query

#### Scenario: Passage sources name their document

- **WHEN** an ask request is served with `WORDSWORTH_ASK_SOURCES=passages`
- **THEN** every source is passages of one retrieved document, under that
  document's id, and at most k passages are passed in all

#### Scenario: A budget past the generator's window is refused

- **WHEN** `WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS` is larger than the generator reads
- **THEN** a scoped `/ask` fails with an error instead of a truncated prompt

#### Scenario: A small dossier is read whole

- **WHEN** `/ask` is scoped to one dossier whose documents fit the token budget
- **THEN** the sources are all documents of that dossier

### Requirement: Ask API

RAG SHALL be exposed as an opt-in `GET /ask?q=` endpoint returning the answer and
its verified citations. An optional `dossier` parameter SHALL narrow retrieval
to that scope, its value resolved as `/search` resolves it (names, or `alle`);
leaving it out keeps `/ask` searching every dossier, as before this change.

#### Scenario: Ask endpoint returns answer with citations

- **WHEN** `GET /ask?q=<question>` is called
- **THEN** it returns the generated answer and the list of verified source ids
