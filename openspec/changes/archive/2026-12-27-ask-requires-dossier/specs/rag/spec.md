## MODIFIED Requirements

### Requirement: Ask API

RAG SHALL be exposed as an opt-in `GET /ask?q=` endpoint returning the answer and
its verified citations. `/ask` SHALL take the same `dossier` scope as `/search`
(names, or `alle` for every dossier), resolved the same way: leaving it out
SHALL be refused with a 400 that says what to add, before anything is retrieved
or generated, wherever dossiers can be resolved. Without a store of dossiers
there is nothing to scope to, and `/ask` answers over everything, as `/search`
does there.

#### Scenario: Ask endpoint returns answer with citations

- **WHEN** `GET /ask?q=<question>&dossier=<name>` is called
- **THEN** it returns the generated answer and the list of verified source ids,
  all from that dossier

#### Scenario: Ask without a scope is refused

- **WHEN** `GET /ask?q=<question>` names no dossier and dossiers can be resolved
- **THEN** it answers 400 with "name a dossier, or 'alle' for every dossier",
  and no model is called

#### Scenario: Asking over everything is possible and deliberate

- **WHEN** `GET /ask?q=<question>&dossier=alle` is called
- **THEN** it answers from all dossiers
