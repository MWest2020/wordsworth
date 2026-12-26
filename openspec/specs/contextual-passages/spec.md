# contextual-passages Specification

## Purpose
A short text in front of a passage that says what its document is -- the idea
of Anthropic's contextual retrieval -- was measured on the Woo collection in
change `contextual-passages-and-rerank` and is not used: written by the local
model it was wrong too often and did not improve recall. What remains is the
writer for offline evaluation, and the rules any future context must keep
(only the document's own de-identified text in, no pseudonym token out, a
failure is an error).

## Requirements

### Requirement: A context is written from the document's own de-identified text

A passage context SHALL be written by a local model from the document's own
de-identified text only (its head, and for a per-passage context the passage).
It SHALL NOT be given the file name, the dossier title, the decision page or
any other metadata. If a context is ever stored, it SHALL be stored with the
model and the prompt version that wrote it.

#### Scenario: The prompt holds only document text

- **WHEN** a context prompt is built for a document
- **THEN** it contains the document's head (at most `HEAD_CHARS` characters)
  and, for a per-passage context, the passage, and nothing else from the
  document's record

### Requirement: A context carries no pseudonym token

Every pseudonym token and every bare pseudonym id SHALL be removed from a
context after it is generated (`summaries.clean`), whatever the prompt asked.
A context that is empty after that SHALL be a `ContextError`.

#### Scenario: An invented token is taken out

- **WHEN** the model answers with a context containing `[PERSOON:3fa9c2d1]`
  or a bare `9e9d0346`
- **THEN** the resulting context contains neither

### Requirement: A context that cannot be written is an error

A model failure, an answer that is not the expected JSON, an empty context or
one longer than `MAX_CONTEXT_CHARS` SHALL raise `ContextError`. An empty
context SHALL never be stored or matched in its place.

#### Scenario: Empty answer raises

- **WHEN** the model answers `{"context": ""}`
- **THEN** `ContextError` is raised

### Requirement: Model-written contexts are not used for ranking

A context written by a model SHALL NOT be used for ranking in production: not
in the keyword match and not in an embedding. Measured in change
`contextual-passages-and-rerank` (194 Woo documents, llama3.2:3b): no recall
gain in either half, and 6 of 10 hand-read contexts stated something their
document does not support (Mark, 2026-12-26, wordsworth #652). The context
writer stays for offline evaluation only; using a context for ranking needs a
new change with a new measurement and Mark's decision. The evaluation SHALL
report the share of each context's content words that do not occur in its
document.

#### Scenario: No context in production ranking

- **WHEN** a passage is indexed, embedded or matched by the production code
- **THEN** no model-written context is part of its text
