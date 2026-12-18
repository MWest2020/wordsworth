# Design

The architect's objectives 1-3 and build 2 of objective 6 on #565 (run
20261207-093242-1058), decided.

## Seal in the interface

```python
def seal(self, document_id: UUID, domain: str, object_key: str,
         data: bytes) -> bytes: ...   # returns the sealed bytes
```

- In-process: `DocumentKeys.mint` and `originals_envelope.seal`, the work
  `OriginalsStore.put_original` does today, in the caller's session.
- Service: `POST /v1/originals/{document_id}/seal?object_key=…&domain=…` with
  the plaintext as the body; returns the sealed bytes.
- wordsworth writes the returned bytes with `objects.put(object_key, sealed)`
  in both drivers; the service holds no S3 credentials.
- Refusals: 409 "another domain" → `DomainConflict`; 409 "object key belongs
  to another document" → new `ObjectClaimed`; 410 → `DocumentDeleted`; 413,
  422 → `KeyServiceRefused(status)`; 503 → `KeyServiceUnavailable`.
- `originals_io.write_original(session, ops, objects, document_id, domain,
  object_key, data)` and `read_original(session, ops, document_id,
  object_key, purpose)` take the `KeyOperations` from the factory. The five
  writers move: `pipeline.py:164`, `recovery.py:99`, `ingest_corpus.py:45`,
  `ingest_manifest.py:161`, `seal_originals.py:121`.
  `originals_from_config` is replaced by `key_operations_config.build_factory`
  for the CLIs, so no CLI builds a `DocumentKeys` or a Transit itself.
- Purposes per reader: `pipeline` process `process`; reprocess `reanonymize`;
  `recovery` `ocr_recovery`; `api.py:738` `redacted_pdf`; `api.py:1583`
  `reveal_pdf`; `seal_verify` `seal_verify`.
- An unsealed object opens with neither driver (`DoesNotOpen`). The runbook
  requires `wordsworth-sealed-orphans` and the copy's `unsealed_key_rows` to be
  zero before the flip.

## Pseudonymise: a token source, then one resolver

`Pseudonymizer` and `ReversibleAnonymizer` take a `TokenSource` (new,
`src/wordsworth/token_source.py`): `token(label, value) -> str`.

- **In-process**: `KeyedTokens(key_provider, mapping_store, domain)`, exactly
  today's `Pseudonymizer.pseudonym`. Behaviour and tokens unchanged.
- **Service**: `CollectingTokens()` returns a placeholder of the token's shape,
  `[<LABEL>:<8 hex>]`, the same placeholder for a repeated `(label, value)`,
  random hex checked against the placeholders already handed out. Foreign
  tokens are neutralised before a run, so every token-shaped string in a
  run's output is one of its placeholders. The survivor check, the
  nested-token rule and the counts work on the shape and the label, so they
  see no difference.
- **The resolver** (`src/wordsworth/token_resolve.py`) runs once per document,
  after every chunk is detected (`chunk-anonymize-text` runs chunks in
  parallel, each with its own collector; the resolver merges them). It
  deduplicates the items, calls `pseudonymise(document_id, domain, items)`
  in slices of at most `WORDSWORTH_KEY_SERVICE_MAX_ITEMS` (default `1000`, the
  service's default cap; read in `key_operations_config`), and replaces every
  placeholder with its token by the token regex. A slice that fails fails the
  document; nothing partial is stored.
- **Callers**: every user of the anonymizer factory (`api.py:1068-1104`,
  ingest and reprocess routes; `reprocess.py:116`). The factory in
  `serve._reversible_wiring` builds the token source from the configured
  driver, and the caller runs the resolver before it stores and links the
  text.
- **Dataset route**: see the open question; with the service driver it answers
  503 and names the gap.
- **`wordsworth-backfill-pseudonyms`** with the service driver exits 2: the
  service registers every token it returns, and the backfill only links
  tokens already in stored text. It belongs before the copy.

"wordsworth builds no key provider for the switched operations" is scoped
per operation and tested that way: with the service driver, the anonymizer's
token source is a `CollectingTokens`, the originals path holds no
`DocumentKeys` and no Transit, and the only `KeyProvider` in the app is the
reveal route's (`create_app(key_provider=…)`), which stays until reveal's
change.

## The box map

`compute_box_map` (`pipeline.py:354`, `537`) takes the `(token, value)` pairs
from the resolver instead of `_clear_values`, which decrypts. The pairs live
in the processing call stack and are dropped after it. In-process keeps
`_clear_values` (unchanged behaviour). With the service driver a missing box
map is rebuilt only by reprocessing from the original;
`docs/how-to/pdf-redaction.md` says so.

## Ordering and compensation

| Operation | Service commits | Then wordsworth | If wordsworth's part fails |
|---|---|---|---|
| pseudonymise | mappings, tokens, known document | text, link, audit record, commit | the document fails as today; the service's registry keeps the tokens (the registry only grows, by design, `pseudonym_registry.register`); a reprocess yields the same tokens. No compensation. |
| seal | the key row | `objects.put`, audit, commit | a key row without an object: harmless (open answers `ObjectMissingError`); a retry seals the same object key and the service reuses the row. No compensation. |
| open | an `access_audit` record | uses the bytes | nothing to undo. |
| delete | keys destroyed, tokens and orphaned mappings removed, scoped grants, tombstone | DB-only work and the `deleted` record, commit | a rerun of the delete: the service answers zeros for the tombstoned document and wordsworth finishes. |

Delete runs the service call after the index entry, the object and the scan
are removed and before the DB-only work (`deletion.py` docstring order),
because destroying the keys is the point of a deletion: a failure must leave
a rerun to do, never a `deleted` record over keys that still exist. Its
`DeletionResult` counts go into the `deleted` record. wordsworth still
deletes its own grant rows (grants stay in wordsworth until access moves).

## 429 and 503

- **Processing (`process`, `reanonymize`, `ocr_recovery`, `seal_verify`)**:
  `RateLimited(retry_after)` is retried after `Retry-After`, at most 3 tries
  and at most 120 s in all, then the step fails like any processing error and
  the document can be reprocessed. `KeyServiceUnavailable` fails the step at
  once. No fallback to in-process, ever.
- **Request routes (`redacted_pdf`, `reveal_pdf`)**: `RateLimited` answers 429
  with the service's `Retry-After`; `KeyServiceUnavailable` answers 503.
- **CLIs**: the same as processing; a failure exits non-zero and names the
  document id.

## The startup refusal

Stays, with its reason changed: "reveal is still in-process; the reveal change
(#524) lifts this". Rejected: lifting it here. In-process reveal resolves
tokens through wordsworth's `pii_mappings`; after the flip new mappings exist
only in the service, so reveal would resolve nothing for every new document,
as a 200. That is a partial switch, the silent fallback the architect warned
about (risk 2 on #565). Tests build the service driver directly, as the seam's
contract tests do.

## Rollback

`wordsworth-cutover-copy back --actor <who>` (in maintenance mode): copies
the rows the service created after the latest `cutover_copied` event
(`pii_mappings`, `key_vault`, `document_keys` by `created_at`;
`document_tokens` with source `minted` into `document_pseudonyms` as
`minted`; for every document tombstoned after it, the in-process key part of
`delete_document`), verifies them with the copy's checks, and appends
`cutover_copied_back` on both sides. Then the driver is set back to
`inprocess`. Rejected: rollback by configuration alone (it loses every token
minted after the flip).

## Deploy manifests

Not a wordsworth file: homelab is GitOps (`MWest2020/homelab`,
`cluster-config/infra/wordsworth/`). `docs/how-to/key-service.md` gets the
literal list the homelab PR carries at the flip: the key-service Deployment
and Service, its init Job, its database and role, the SOPS secret with
`KEYSERVICE_SERVICE_TOKENS`, `KEYSERVICE_OPENBAO_TOKEN` and
`WORDSWORTH_KEY_SERVICE_TOKEN`, the api's `WORDSWORTH_KEY_OPERATIONS`,
`WORDSWORTH_KEY_SERVICE_URL`, `WORDSWORTH_KEY_SERVICE_MAX_ITEMS`, the
NetworkPolicy that admits only wordsworth's pods, and the one-off Job that
runs `wordsworth-cutover-copy`. The coding session makes that PR when the
flip is scheduled, at night with the rollback ready.

## Layout

New modules only, each at or under 200 lines: `token_source.py`,
`token_resolve.py`, `cutover_copy_back.py`. `api.py` (2050) and `grants.py`
(382) are already over; changes there are call-site edits only.
