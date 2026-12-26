## ADDED Requirements

### Requirement: A context is written from the document's own de-identified text

A passage context SHALL be written by a local model from the document's own
de-identified text only (its head, and for a per-passage context the passage).
It SHALL NOT be given the file name, the dossier title, the decision page or
any other metadata. It SHALL be stored with the model and the prompt version
that wrote it.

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
- **THEN** the stored context contains neither

### Requirement: A context that cannot be written is an error

A model failure, an answer that is not the expected JSON, an empty context or
one longer than `MAX_CONTEXT_CHARS` SHALL raise `ContextError`. An empty
context SHALL never be stored or matched in its place.

#### Scenario: Empty answer raises

- **WHEN** the model answers `{"context": ""}`
- **THEN** `ContextError` is raised

### Requirement: Contexts stay off until measured

Contexts SHALL be used for ranking only behind a setting that defaults to off,
and SHALL NOT be switched on in production before the evaluation of change
`contextual-passages-and-rerank` has met its success criteria and Mark has
decided. The evaluation SHALL report the share of each context's content words
that do not occur in its document.

#### Scenario: Default off

- **WHEN** no context setting is given
- **THEN** no passage is matched or embedded with a context
