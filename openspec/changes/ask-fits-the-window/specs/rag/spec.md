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

Of the chosen sources, the model receives those that fit its window, in rank
order (Requirement: The prompt fits the model's window).

#### Scenario: Sources come from hybrid retrieval

- **WHEN** an ask request is served with the default settings and the top-k
  hybrid hits fit the window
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

## ADDED Requirements

### Requirement: The prompt fits the model's window

The window SHALL be set explicitly on every call of the generator
(`WORDSWORTH_LLM_NUM_CTX`, sent as `num_ctx`), and the prompt of `/ask` SHALL
be sized to it before the call, leaving `WORDSWORTH_LLM_NUM_PREDICT` tokens
for the answer: the local model cuts a longer prompt without an error and
keeps its end, dropping the instructions and the best-ranked sources (seen on
the cluster's Ollama 0.6.8, wordsworth #653).

The instructions and the question SHALL go in whole. Sources SHALL go in by
rank, whole, while they fit; the first that does not fit SHALL be cut at a word
boundary when a useful part of it fits, and every source after it SHALL be
dropped; a lower-ranked source SHALL NOT take a higher-ranked one's place.
What was dropped or cut SHALL be returned with the answer, and only sources
that were sent can be cited.

A question that leaves no room for the answer or for any source SHALL be
refused before the model is called. A prompt the model reports as longer than the
window less the answer SHALL fail the request; its answer is never returned.

#### Scenario: Sources past the window are dropped and reported

- **WHEN** the top-k sources together do not fit the window
- **THEN** the generator receives the highest-ranked sources that fit (the last
  of them possibly cut), and the answer's `budget` names the dropped and the
  cut source

#### Scenario: A question too long for the window is refused

- **WHEN** `/ask` is called with a question that with the instructions leaves
  no room for the answer or a source
- **THEN** it answers 422 with a message and the model is not called

#### Scenario: A prompt at the window fails loud

- **WHEN** the model reports a prompt longer than the window less the answer
- **THEN** the request fails with a generation error and no answer is returned
