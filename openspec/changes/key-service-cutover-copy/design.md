# Design

Every point the architect named for the copy on #565 (run
20261207-093242-1058, objective 5 and build 1 of objective 6) is decided here.

## Where it runs and what it reaches

A one-off command, run by a person, in a pod or shell that has both
environments. It is the only place where wordsworth's database and the
service's database meet; the api pod keeps no `KEYSERVICE_*` setting.

| Side | Read from | Through |
|---|---|---|
| wordsworth database | `WORDSWORTH_DATABASE_URL` | `wordsworth.db.make_engine` |
| wordsworth keys (mappings) | wordsworth's OpenBao settings | `DurableKeyProvider` over wordsworth's `PostgresKeyVaultStore` |
| wordsworth originals | wordsworth's object-store settings | `OriginalsStore` (objects + `DocumentKeys`) |
| service database | `KEYSERVICE_DATABASE_URL` | `wordsworth.keyservice.db.make_engine` |
| service keys (mappings) | `KEYSERVICE_OPENBAO_URL`, `KEYSERVICE_OPENBAO_TOKEN`, `KEYSERVICE_TRANSIT_KEK` | `DurableKeyProvider` over the service's `stores_pii.PostgresKeyVaultStore` |
| service keys (originals) | the same OpenBao settings | `keyservice.doc_keys.DocumentKeys`, which unwraps under each row's own `kek_ref` |

Before it opens anything it runs `keyservice.db.check_refuse_to_start` and
`check_openbao_refuse_to_start` on the service's settings, so pointing the
service side at wordsworth's database is refused by the same rules the service
uses. A missing setting exits 2 and names the variable, never its value.

Rejected: copying through the service's HTTP API. There is no bulk route, and
adding one would leave a write surface for keys and mappings behind the
service token after the cutover. A command that holds both credentials for the
length of one run is narrower. Its residual: the operator's shell holds both
database credentials and both OpenBao tokens while it runs. The runbook says
so.

## Modules

Each at or under 200 lines (AGENTS.md); none in `keyservice/`, because the
command imports wordsworth's models and the service package must not
(`keyservice/models.py` docstring).

- `src/wordsworth/cutover_copy.py`: preconditions, the two transactions, the
  three modes, the window record.
- `src/wordsworth/cutover_copy_tables.py`: the table map below, copying in
  batches (`yield_per`), never loading a whole table.
- `src/wordsworth/cutover_copy_verify.py`: the checks below; returns a
  `CopyReport` (counts per check, a list of failed check names, no values).
- `src/wordsworth/cutover_copy_keys.py`: builds the two key paths from the
  settings in the table above. Tests inject their own (`FakeTransit`).
- `src/wordsworth/cutover_copy_cli.py`: `main(argv, *, sides=None)`, argparse,
  the JSON report on stdout, exit codes. Entry point `wordsworth-cutover-copy`
  in `pyproject.toml`.

## The table map

| wordsworth | service | rule |
|---|---|---|
| every `documents` row | `known_documents` | `id` kept; `domain` = `pipeline.document_domain` (the `register` record, default domain for a legacy one); `registered_at` = the `register` record's `ts`; `deleted_at` = `ts` of the latest transition to the deleted state, else NULL |
| `key_vault` | `key_vault` | every row, every column as is, retired keys included |
| `pii_mappings` | `pii_mappings` | every row as is |
| `document_keys` | `document_keys` | every row as is, `sealed_at` NULL included; the document must be in `known_documents` (the foreign key enforces it) |
| `document_pseudonyms` | `document_tokens` | `pseudonym` → `token`; `minted` → `copied_minted`, `backfilled` → `copied_backfilled`; any other source aborts |

Order: `known_documents` first (two foreign keys point at it), then the rest.

Not copied, on purpose:

- `roles`, `group_roles`, `grants`: they stay in wordsworth until reveal moves
  (#610, #524) and are `key-service-cutover-access`'s. The service's
  `beheerder` row from `wordsworth-keyservice-init` is left alone.
- `key_lifecycle_events`: see "The window record".
- `access_audit`, `service_state`: the service's own, with no wordsworth source.

## Preconditions

`copy` refuses (exit 2, nothing written) when:

1. maintenance mode is off (`maintenance.is_on`), because a write after the
   read would make the copy stale before the switch;
2. any of `known_documents`, `document_tokens`, `key_vault`, `pii_mappings`,
   `document_keys` in the service's database holds a row. The message names
   the tables and counts. There is no overwrite and no merge: an aborted copy
   leaves them empty, and a second real copy means recreating the service's
   database (the runbook already says its schema changes that way until the
   cutover).

`rehearse` checks only (2): it never commits, and its wordsworth read is a
snapshot, so it is consistent without maintenance. `verify` checks neither.

## Transactions and locks

- **wordsworth**: one `REPEATABLE READ`, read-only transaction for every read,
  so all tables come from one snapshot. `copy` then appends one event in a
  second, short transaction (lock 4772, `key_audit_pg.append`).
- **service**: one transaction for the whole copy and its verification. It
  takes the registry lock (4781) first and the service's key-lifecycle lock
  (4783) only for the window event, in the order of
  `docs/reference/lock-order.md`. A failed check rolls it back. `rehearse`
  always rolls it back.
- **Order on success**: verify, append the service's event, append
  wordsworth's event (it names the service event's `seq` and `hash`), commit
  the service, commit wordsworth. If wordsworth's commit fails after the
  service's, the command exits 1 and says so; the runbook's answer is to
  recreate the service database and copy again. The window cannot start from
  a copy wordsworth has no record of.

## The checks

Each is a count of rows checked and of rows that failed. A failed check names
itself, never a row's value, token or key.

1. **Counts**: rows per table on both sides equal; `document_tokens` per
   source equals `document_pseudonyms` per source.
2. **Vault**: every `key_vault` row has the same `key_id`, `scope`, `status`
   and byte-equal `wrapped_material` on both sides.
3. **Mappings decrypt**: for every `pii_mappings` row, the value decrypted
   with wordsworth's key equals the value decrypted with the service's key
   for the same `key_id`. Keys are looked up by `key_id` only
   (`DurableKeyProvider.key`); nothing calls `current_key`, so verification
   never mints. A `key_id` missing on either side, or an unwrap that fails,
   is a failed row. This is what proves `KEYSERVICE_TRANSIT_KEK` is the KEK
   wordsworth's vault is wrapped under.
4. **Originals open**: for every `document_keys` row with `sealed_at` set, the
   sealed bytes are read once (`objects.get_raw`), opened in-process and
   through the service's `DocumentKeys` (`originals_envelope.open` with each
   side's key), and the SHA-256 of both plaintexts compared. A missing object,
   an unwrap failure or a tag failure is a failed row. Rows with `sealed_at`
   NULL are copied and counted (`unsealed_key_rows` in the report), not
   opened.
5. **Domains**: every `known_documents.domain` equals
   `pipeline.document_domain` for that id; every deleted document has a
   `deleted_at`, every live one has none.
6. **Registry complete**: for every live document,
   `pseudonym_registry.tokens_in(anonymized_text)` is a subset of its copied
   `document_tokens`. A gap here is a gap in wordsworth's own registry; the
   runbook says to run `wordsworth-backfill-pseudonyms` and rehearse again.

Working assumption: a check 4 failure during a `rehearse` may be a concurrent
reseal, not a broken copy. The originals sit in the object store, outside the
`REPEATABLE READ` snapshot, so a reseal landing between the snapshot and the
read of the object makes the sealed bytes differ from what the snapshot's key
opens. Maintenance mode excludes this for `copy`; `rehearse` runs without it.
The runbook therefore says: re-run the rehearsal before acting on a check 4
failure. This is an assumption, not a measured cause.

Rejected: sampling (the one broken key is the one a sample misses); comparing
ciphertexts only (it would not prove the service can unwrap); holding both
plaintexts for an original (a digest per side is enough to compare).

## The window record

wordsworth's `key_lifecycle_events` is not copied. Its history is
wordsworth's and stays there, append-only and exported by
`key_audit_export`; it also holds facts the service has no part in (dossier
renames, maintenance). The service's own stream already has events of its own
(`wordsworth-keyservice-init`), so a verbatim copy would not chain, and a
re-hashed copy would be a second history.

Instead a successful `copy` writes one event on each side, action
`cutover_copied`, actor from `--actor`:

- service (`keyservice.lifecycle.append_lifecycle`): payload = the counts per
  table, and wordsworth's key-lifecycle head as `lifecycle_head_seq` and
  `lifecycle_head_hash`, and its audit-chain head as `audit_head_seq` and
  `audit_head_hash`, at the snapshot;
- wordsworth (`key_audit_pg.append`): payload = the same counts and the
  service event's position as `service_event_seq` and `service_event_hash`.

No payload field is named `seq` or `hash`: `key_audit_pg._ENVELOPE` holds
`seq`, `ts`, `stage`, `action`, `actor`, `prev_hash` and `hash`, and
`verify_chain` strips those names from a row to rebuild the payload. A payload
field with an envelope name would collide with the envelope when the range is
exported and verified, so each head gets its own distinct name.

The drop's 7-day window is measured from wordsworth's `cutover_copied` event,
the latest one (`key-service-cutover-drop` reads its own database). The action
name is a constant in `cutover_copy.py`, not in `key_audit.py` (199 lines),
as `maintenance.py` did.

## Nothing switches

The command changes no driver and no setting. `key_operations_config`
keeps refusing `service`; only `_SWITCH_CHANGE` changes, to
`key-service-cutover-operations`, so the refusal names a change that exists.

## Output and exit codes

One JSON object on stdout: mode, checks with `checked` and `failed`,
`unsealed_key_rows`, the tables copied with counts, and `committed`
(true only for a successful `copy`). Nothing else is printed; logging carries
ids and counts only.

| Exit | Meaning |
|---|---|
| 0 | every check passed (and `copy` committed) |
| 1 | a check failed or the final commit failed; nothing committed on the service side unless the report says otherwise |
| 2 | refused before copying: a setting missing, the same database, maintenance off, target not empty, or bad arguments |

## Tests

Two-database tests with the fixtures from `tests/conftest.py`
(`keyservice_database_url`, `keyservice_session_factory`), `FakeTransit`
and `InMemoryObjectStore`, in new modules each at or under 200 lines. The
build first put the command's tests in one `tests/test_cutover_copy.py` of 225
lines and the reviewer blocked on the cap, so they are split by concern, not
kept in one file:

- `tests/test_cutover_copy_copy.py`: `copy`, `rehearse` and `verify` on a clean
  seed, the service rows, the window record on both sides and both chains,
  and an export and verification of a range holding the `cutover_copied` event
  (`key_audit_export`), which fails if a payload field collides with the
  envelope.
- `tests/test_cutover_copy_failure.py`: the refusals (maintenance off, target
  not empty, same database, missing setting) and a failed check (exit 1,
  service tables empty, wordsworth unchanged).
- `tests/test_cutover_copy_mismatch.py`: one injected mismatch per check.
- `tests/test_cutover_copy_hygiene.py`: log and output capture.
- Shared seed, `sides` fixture and helpers go in `tests/conftest.py` or one
  helper module (`tests/cutover_copy_support.py`), not copied between files.
  Whichever holds them also stays at or under 200 lines.

The builder runs the line-limit check over `tests/` as well as `src/` before it
finishes (tasks.md). A mismatch is
injected by calling `cutover_copy_tables.copy_all` and then changing one row
in the service session before `cutover_copy_verify.verify`, and through the
CLI by a `sides` fixture whose service key path unwraps one key differently.
Database tests need a live Postgres; a skipped run proves nothing (AGENTS.md).
