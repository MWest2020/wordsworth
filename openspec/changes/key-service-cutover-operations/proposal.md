# key-service-cutover-operations

## Why

The second of the three builds split from `key-service-cutover-switch` after
the architect's FAIL on 7 Dec 2026 (#565; decision #610, Mark 17 Dec: "Doe wat
de architect voorstelt"). It wires wordsworth's callers to the `KeyOperations`
seam so that, with the service driver configured, pseudonymise, seal, open and
delete go to the key service. It answers the points the architect found
missing: seal through the interface, the re-cut of `ReversibleAnonymizer`, the
ordering and compensation per operation, the 429 policy, the box map without
a decrypting route, the deploy manifests and the startup refusal.

It is built only after `key-service-cutover-copy` is archived.

## What changes

- **Seal joins the interface**: `KeyOperations.seal(document_id, domain,
  object_key, data) -> bytes`, in both drivers. Every writer of an original
  (`pipeline`, `recovery`, `ingest_corpus`, `ingest_manifest`,
  `seal_originals`) seals through it; every reader opens through
  `open_original` with a named purpose.
- **Pseudonymise: collect, then resolve once per document.** The anonymizer
  keeps detecting as today but asks a token source for each token. In-process
  that is today's `Pseudonymizer`; with the service it hands out a
  placeholder of the token's shape and records the `(type, value)`. After the
  whole document is detected, one resolver calls `pseudonymise` in slices of
  at most `WORDSWORTH_KEY_SERVICE_MAX_ITEMS` and replaces each placeholder
  with its token. The pairs it holds in memory build the box map, so no route
  decrypts a mapping for it.
- **Ordering and compensation, per operation**, and the 429/503 policy
  (`design.md`).
- **Delete** calls the service after the object, scan and index entry are
  gone and before wordsworth's own database work, so a rerun finishes either
  half.
- **The rollback copy**: `wordsworth-cutover-copy back` copies what the
  service created after the `cutover_copied` event back into wordsworth's
  tables, so rolling back to in-process loses nothing.
- **Docs**: the cutover runbook (order, flip, rollback), the deploy manifests
  as a literal list for the homelab PR, and every changed reference.

## What stays

- **The startup refusal stays.** `WORDSWORTH_KEY_OPERATIONS=service` keeps
  refusing to start, with a new reason: reveal is still in-process. In-process
  reveal reads wordsworth's own `pii_mappings` and grants, and a token minted
  by the service after the flip has no mapping there, so every document
  processed after the flip would silently reveal nothing. The flip in
  production therefore waits for reveal's change (#524), which lifts the
  refusal. This change makes the callers ready and proves them with the
  service driver in tests; it does not make a partial switch possible.
- **Reveal is untouched**, its routes, driver, statuses and authorisation.
- **Grants, roles and group mappings** stay in wordsworth:
  `key-service-cutover-access`.

## Open questions

- **Dataset pseudonymisation with the service driver (`POST
  /datasets/pseudonymize`).** A dataset is not a document, and the service's
  `pseudonymise` needs a known document. Default: with the service driver the
  route answers 503 naming this gap, and a follow-up change gives datasets a
  place in the service. The in-process route is unchanged.

## Depends on

`key-service-cutover-copy` (archived first: the copy, the window record, the
two-database fixtures it adds), and everything it depends on.
