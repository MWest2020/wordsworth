# Proposal: ask-requires-dossier

## Why

`/search` and `/hybrid` refuse a request that names no dossier (change
`dossier-scope`): a forgotten scope must not be able to mean the widest
possible answer. `/ask` was left out of that rule and searched every dossier
when `dossier` was missing; change `contextual-passages-and-rerank` only added
an optional scope. `/ask` reads the same corpus and hands it to a model, so
the reason applies to it at least as much. Mark decided on 2026-12-26 that
`/ask` requires a scope too, as a separate change (wordsworth #652, question 3).

## What Changes

- **`/ask` without `dossier` is a 400**, with the same message as `/search`
  ("name a dossier, or 'alle' for every dossier"), before anything is
  retrieved or generated.
- `dossier=alle` keeps the old behaviour, as an explicit choice; names (one or
  several, comma-separated) narrow as for `/search`; an unknown name stays a 400.
- A deployment without a dossier store (no database) keeps answering over
  everything, exactly as `/search` does there.

**BREAKING** for callers of `/ask` that leave `dossier` out. In the
repositories that is the CLI's `wordsworth ask`, which gains a required
`--dossier` like `search` and `hybrid`; the console does not call `/ask`. An
outside script gets a 400 telling it what to add.

## Capabilities

### Modified Capabilities

- `rag`: the Ask API requires a dossier scope.
- `dossiers`: "a search states its scope" names `/ask` among the searches.

## Impact

- Code: `/ask` in `api.py` resolves `dossier` with the same `_scope` as
  `/search`; `wordsworth ask --dossier` in `client.py`; tests.
- Docs: `docs/how-to/ask-passages-and-rerank.md`, `docs/reference/cli.md`,
  `README.md`.
- Rollback: revert the image digest; no data change.
