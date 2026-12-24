# key-service-cutover-copy

## Why

Split from `key-service-cutover-switch` after the architect's FAIL on 7 Dec
2026 (#565, run 20261207-093242-1058): the switch was "several builds in one"
and contradicted itself on grants. The architect proposed three builds: the
copy, then the operations, then access. Mark decided on 17 Dec (#610): "Doe
wat de architect voorstelt." This is the first of the three, and no switch
build starts before it is merged.

The copy is the one part of the switch that can be built and proven on its
own: it reads wordsworth's key state, writes it into the key service's
database, and verifies it. Nothing switches. wordsworth keeps every
in-process driver, and `WORDSWORTH_KEY_OPERATIONS=service` keeps refusing to
start.

## What changes

- **A command, `wordsworth-cutover-copy`**, with three modes:
  - `copy --actor <who>`: copies and verifies in one transaction on the
    service's side, and commits only when every check passes. It refuses
    unless maintenance mode is on and the copied tables in the service's
    database are empty.
  - `rehearse --actor <who>`: the same copy and the same checks, always rolled
    back. It needs no maintenance mode, so it can run against production data
    before the real cutover.
  - `verify`: the same checks against a copy that already exists, read-only on
    both sides.
- **The table map**, from wordsworth's database into the service's:
  `key_vault`, `pii_mappings` and `document_keys` as they are;
  `document_pseudonyms` into `document_tokens`, with the source
  `copied_minted` or `copied_backfilled`; every document into
  `known_documents` with the domain from its `register` record, and a tombstone
  (`deleted_at`) for a deleted one.
- **The verification**, every check a count and never a value: row counts per
  table and per source; key-vault rows byte-equal; every mapping decrypts to
  the same value through wordsworth's keys and through the service's; every
  sealed original opens through the service's key path to the same plaintext
  digest as in-process; every domain equals its `register` record; every token
  in every live document's current text is in that document's copied registry.
  Any mismatch aborts, and the service's tables are left as they were.
- **The window record**: a successful `copy` appends a `cutover_copied` event
  to the service's key-lifecycle stream and a twin to wordsworth's. The drop's
  7-day window is measured from wordsworth's event.
- **The startup refusal names the next change**:
  `WORDSWORTH_KEY_OPERATIONS=service` still refuses, and its message now names
  `key-service-cutover-operations` instead of the withdrawn switch.
- **Docs**: the command, the runbook steps for a rehearsal and a copy, and the
  locks it takes.

## Not in this change

- Any caller on the service driver, seal, the box map, compensation, the 429
  policy, the deploy manifests and lifting the startup refusal:
  `key-service-cutover-operations`.
- Roles, group mappings and grants, and the management endpoints:
  `key-service-cutover-access`. Grants and roles stay in wordsworth until
  reveal moves (#524, #610), so this copy leaves them alone.
- The key-lifecycle history itself. wordsworth's stream stays in wordsworth
  (append-only, exported by `key_audit_export`); the copy links the two streams
  by one event each instead of copying rows (see `design.md`).
- Reveal. It stays in-process and untouched.

## Open questions

None for Mark. The architect's findings for this part (the command and module,
the two-database wiring, the table-by-table map, the window record) are
settled in `design.md`.

## Depends on

Archived: `key-service-cutover-seam` (the two-database test fixtures, the
startup refusal), `key-service-cutover-maintenance` (the write pause the copy
requires), `key-service-skeleton`, `key-service-pseudonymise`,
`key-service-originals`, `key-service-delete` (the service's tables).
