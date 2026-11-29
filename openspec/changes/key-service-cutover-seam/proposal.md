# key-service-cutover-seam

## Why

`key-service-cutover` was split after the architect failed it twice (#559,
#561): "the change is several builds in one and a builder would have to
guess". This is the first build, the seam only: the interface both kinds of
driver share, the choice of driver by configuration, and the tests that prove
both. Nothing in it touches the switch or the drop, and production behaviour
does not change: the in-process drivers stay the default and no route is
rewired to the interface yet.

The plan it belongs to is ADR-0009 migration step 2: the seam and
`key-service-cutover-maintenance` (independent of each other), then
`key-service-cutover-switch`, then `key-service-cutover-drop`.

Maintenance mode was part of this change until 29 Nov. The architect passed
the amended change, then the builder ran out of budget (#564) with the seam
done and tested and maintenance mode half done. The two share no code, so
maintenance mode moved, with its decisions unchanged, to
`key-service-cutover-maintenance`.

## What changes

- **The seam.** One interface, `KeyOperations`, with three operations that
  wordsworth asks of a key authority: `pseudonymise(document_id, domain,
  items)`, `open_original(document_id, object_key, purpose)` and
  `delete_document(document_id)`. An in-process driver implements it on
  `Pseudonymizer`, `DurableKeyProvider`, `PostgresMappingStore`,
  `OriginalsStore` and the deletion helpers; a service driver implements it as
  calls to the key service's `/v1` routes. The service driver exposes no
  operation that returns key material or ciphertext. `KeyProvider` and
  `MappingStore` are not the shared interface. Reveal and seal are not in it.
  The exact signatures, exceptions and module names are in `design.md`.
- **A transaction contract** on the interface: the in-process driver works in
  the caller's session and leaves storing and linking the mapping rows to the
  caller (`pseudonym_registry.link`), as today; the service driver commits in
  the key service before it answers and does not roll back with the caller.
- **Driver selection by configuration**: `WORDSWORTH_KEY_OPERATIONS`
  (`inprocess`, the default, or `service`), plus `WORDSWORTH_KEY_SERVICE_URL`,
  `WORDSWORTH_KEY_SERVICE_TOKEN` and `WORDSWORTH_KEY_SERVICE_TIMEOUT` for the
  service driver. An unknown value refuses to start. `service` also refuses to
  start while no caller is wired to the interface (all of this change), with a
  message that names `key-service-cutover-switch`.
- **Contract tests** run the same module against both drivers and list the
  differences they do not compare; they are the proof that the later switch
  changes no behaviour.
- **A pin test** that tokens are the same only while the key vault is the same
  (same key ids, material, scopes).

## Done before this build (not tasks)

- **The parent's duplicate requirements are gone.** This amend deletes every
  spec delta of the withdrawn `key-service-cutover`: the seam requirements,
  "After the switch of a key operation the key service alone performs it", the
  reveal-api requirement and "Cutover is verified and reversible". It marks
  the parent `skip_specs: true` so `openspec validate --strict` still passes,
  which makes its proposal's claim "the spec deltas are removed" true. Each
  requirement now has one source: the seam, the switch or the drop.
- **The roadmap** (parts 2a to 2d and 3 done with evidence, the cutover item
  naming the three builds) was updated by #573. This build only adds the
  seam's outcome to the open cutover item (`tasks.md` §6).

## Not in this change

The switch of any operation to the service, rewiring any existing caller
(pipeline, reprocess, deletion, PDF routes) to the interface, sealing through
the interface, the migration and its verification, waiting for in-flight
writes to finish before a copy, ordering and compensation when a caller's own
write fails after a service operation committed, the management endpoints,
the box-map change, reveal, deploy manifests for the service token, the
drop of the old tables, and maintenance mode. Each belongs to
`key-service-cutover-switch`, `key-service-cutover-drop` or
`key-service-cutover-maintenance`.

## Decisions settled in this amend

The architect failed this change twice on #564. Every open point now has a
decision; `design.md` gives each one with its reason. Where neither the
architect nor odin's decisions on #564 settled a point, the choice is marked
"chosen in this amend" in `design.md`.

| Gap (architect, #564) | Decision | Where |
|---|---|---|
| Transaction contract undefined, who writes the buffered mappings | Factory over the caller's session; the caller keeps calling `pseudonym_registry.link`; the service driver buffers nothing | design "Transaction contract" |
| `open_original(document_id, purpose)` not implementable | `open_original(document_id, object_key, purpose)`; wordsworth reads the sealed bytes from its object store in both drivers; purpose from a fixed list equal to the service's | design "The interface" |
| "Same results" undefined where the drivers differ | One exception per refusal, and a written list of the differences the contract tests do not compare | design "Refusals" and "What the contract does not compare" |
| No key-service settings or client in wordsworth | `WORDSWORTH_KEY_*` settings in a new module; a missing URL or token is refused when the service driver is built | design "Configuration" |
| Where the tests live, which databases | New modules in `tests/`, not under `tests/keyservice/`; the two-database fixtures move up to `tests/conftest.py` | design "Tests" |
| §5 told the builder to read an unreadable issue comment | Removed; its findings are the rows above | this table |
| Maintenance mode (storage, command, paused set, CLI writers, deletion) | Decided, then moved with the decisions to `key-service-cutover-maintenance` | that change's `design.md` |

## Depends on

`key-service-skeleton`, `key-service-pseudonymise`, `key-service-originals`,
`key-service-open-limits`, `key-service-delete`, `key-service-reveal` (all
archived).
