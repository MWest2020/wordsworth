---
status: current
last_reviewed: 2026-12-31
---

# Lock order

Every transaction that writes about a document takes its locks in one order.
Two transactions that both follow it can wait for each other, but never in a
circle, so PostgreSQL has no deadlock to break. A new writer follows this
page; a writer that cannot is a finding, not an exception to add quietly.

## The order

| # | Lock | Mode | Taken by |
|---|------|------|----------|
| 1 | `documents` rows, by `id` when several | `FOR NO KEY UPDATE` by a writer that changes or removes the document; `FOR SHARE` by one that only needs it to stay as it is | deletion (`deletion_keys.doomed`), dossier deletion (`dossier_locks.lock_members`), supersession, dedupe, OCR recovery, `release_deleted.release`; `ingest` (`ingest_lock.lock_live`), the API's already-indexed path (`lock_live_for`), `process`, `reanonymize` and the pseudonym backfill (`lock_for_process`) |
| 2 | `document_keys` rows, by `object_key` | `FOR UPDATE` | deletion (`deletion_keys.doomed`) |
| 3 | the audit chain's advisory lock (key 4771) | `pg_advisory_xact_lock` | every `audit.append`; `audit.lock_chain` for a writer that decides something under it, and for the detection-feedback route, which takes it before it reads (#515) |
| 4 | `pii_mappings` rows, by `pseudonym` | inserted (`ON CONFLICT DO NOTHING`) and held `FOR KEY SHARE` by a run that stores or links them; `FOR UPDATE` by a deletion that removes them | `mapping_buffer.write_pending`, reached through `pseudonym_registry.link` (`process`, `reanonymize`, the pseudonym backfill) and called by the dataset run before its record; `deletion_mappings.remove` |

All of them last until the transaction ends. A writer holds its rows before
its first audit record, and writes or locks a `pii_mappings` row only once it
holds the chain lock. Reading one takes no lock and is outside the order: a
reveal reads mapping rows with a plain `SELECT` before its access record
takes the chain lock, and the pdf-redaction box map reads them the same
way; each statement sees what was committed when it started, and waits for
no writer. `audit.lock_chain` flushes the session before it locks, so a row
change that is still pending reaches the database before the chain lock and
not under it.

### The second chain: key lifecycle

`key_audit_pg.append` takes its own advisory lock (key 4772) for the
key-lifecycle stream: grants issued and revoked, role and group-role
changes, dossier renames, key rotations. It is taken last, after whatever
rows the change itself writes (the grant, role or dossier row, or the
mapping rows a rotation re-encrypts). No transaction takes it together with
the document chain lock (4771). A writer that would need both is a finding
to settle on this page first, not an order to improvise.

`shares.revoke` (console-share-service) locks the share's `grants` rows `FOR
UPDATE` before revoking any of them -- before the first `grant_revoked`
record, and so before lock 4772. Two revokes of the same share at once
therefore wait on the row lock, not on each other's audit write: the second
waits for the first's commit, then finds every row already revoked and
writes no event, so the stream holds exactly one `grant_revoked` per grant,
never two.

### The pdfium lock, inside one process

`pdfium_lock.PDFIUM_LOCK` is not a database lock: it keeps the threads of one
process out of pdfium at the same time (#671). It comes last. A transaction may
wait for it while holding any lock above; the box map and `reveal.pdf` do so
under the chain lock (4771). The reverse never happens: code that holds it makes
no database, store or network call, so there is no circle. The wait under the
chain lock is why a render gives the lock back between pages.

## What follows from it

- **Several documents in one transaction: lock them all first.** The first
  audit record takes the chain lock and keeps it. A dossier deletion
  therefore locks every member, and every row sharing their objects, before
  it deletes the first one (#460, #462); `wordsworth-dedupe` locks every copy
  of an object before it retires the first (#466).
- **Lock the row before the record, and read it again.** A writer that
  only set an attribute and appended took the chain lock first and asked for
  the row under it. `release_deleted.release` locks the row, checks that the
  key is still the one it was sent for, and then appends (#466).
- **Adding to an existing document needs its row.** A deletion decides what
  it removes once it holds the rows. Whoever adds something to a document
  without going through `ingest` -- the API's already-indexed path adding a
  dossier membership -- locks the row `FOR SHARE` and checks that the
  document is still live (`ingest_lock.lock_live_for`), or the addition lands
  on a document that is being deleted (#466).
- **`pii_mappings` is written under the chain lock, never before.** The
  table is global: one value is one token everywhere. An anonymizer meets
  values in text order, long before its run holds the chain lock, so
  `PostgresMappingStore.put` only buffers the row on the session.
  `mapping_buffer.write_pending` stores the buffered rows once the chain lock
  is held, in pseudonym order. A row inserted earlier, uncommitted, was a
  lock ahead of the chain lock: two runs minting the same new values waited
  for each other in a circle (#504). It then holds the rows it linked `FOR
  KEY SHARE`. That is defence in depth: every deleter decides under the
  chain lock, which the linking run keeps until it commits, so the chain
  lock alone keeps the rows; the hold makes a `DELETE` outside that rule
  wait instead of succeed.
- **The chain lock also guards the link between a document and a mapping.**
  A deletion removes a mapping only when no other document is linked to it
  (`document_pseudonyms`), and decides that under the chain lock;
  `pseudonym_registry.link` stores the mappings and links under the same
  lock. So either the link is committed and the deletion sees it, or the
  deletion committed first and the linking run stores the mapping again
  (#465). Every caller that links goes through `link`.
- **A `put` is written explicitly, or the commit is refused.** Only
  `write_pending` (`mapping_buffer.py`) writes buffered rows; nothing writes them at commit. A
  caller that appends an audit record after its `put`s calls `write_pending`
  before that record (the dataset run), so the order on this page is visible
  in the code. An outermost commit with rows still buffered raises
  `UnwrittenMappings` -- loud, never a silent loss. The buffer ends with the
  outermost transaction (commit, rollback or `close`). A savepoint is not
  that: its release writes nothing and takes no lock, and its rollback drops
  nothing (`register_live` and `dossiers.add` roll one back on a lost race
  in the middle of a run). `write_pending` itself is refused inside a
  savepoint (`WriteInSavepoint`), whose rollback would take the stored rows
  and the chain lock with it.
- **Chain lock first, then read: only for a writer that waits for no row
  lock afterwards.** The detection-feedback route (`POST
  /documents/{id}/feedback`, #515) takes the chain lock, then reads the
  document's state, then appends. A deletion either committed first (the
  route answers 410 and appends nothing) or waits for the route's commit.
  The route does take one row lock under the chain lock: like every
  `audit.append`, its insert into `audit_records` takes `FOR KEY SHARE` on
  the `documents` row through the foreign key. That lock cannot wait, because
  it conflicts only with `FOR UPDATE` (or a key change or delete), and
  nothing takes `FOR UPDATE` on `documents`: writers take `FOR NO KEY
  UPDATE` or `FOR SHARE` (row 1), and no row is ever deleted. A writer that
  asks for any stronger row lock must take it before the chain lock, as
  above; so must anyone who would take `FOR UPDATE` on `documents`.
- **A reader that waited reads again.** Under READ COMMITTED a statement
  after the wait sees what the other transaction committed. `reanonymize`
  returns the state it found; `reprocess` counts a document that was deleted
  in between as `skipped`, not as `reanonymized`, and logs a
  `reprocess_skipped` line with that state (#469).
- **A dry run takes no lock** and waits for nothing.

## Known exceptions

- **Key rotation** (`mapping_store.reencrypt`) updates mapping rows without
  the chain lock. It is an operator action; do not run it beside deletions.
- **A dossier deletion's later members.** A single deletion's text and grant
  rows are deleted before it takes the chain lock. A dossier deletion holds
  the chain lock from its first member's record on, so for members 2..n
  those rows are asked for under it (#512).
- **The `dossiers` row is not in the order yet.** Adding a membership takes
  a key-share lock on it (the foreign key) and then appends; a dossier
  deletion appends first and deletes the row last (#510).

## The key service's database

A different database from wordsworth's (ADR-0009): its own lock order, on
its own rows. Nothing above this section changes -- wordsworth's "never
together with 4771" is about wordsworth's database, and does not apply here.
The service's advisory keys (4781, 4782, 4783) are likewise its own; they
coexist with wordsworth's 4771 and 4772 only in the sense that both
databases use the `pg_advisory_xact_lock` mechanism, never in the same
transaction (the two databases never share one).

| # | Lock | Mode | Taken by |
|---|------|------|----------|
| 1 | the registry advisory lock (key 4781) | `pg_advisory_xact_lock` | `pseudonymise` (`key-service-pseudonymise`), `seal` (`key-service-originals`), `DELETE /v1/documents` (`key-service-delete`) |
| 2 | the `known_documents` row | plain read/insert under lock 1 | the same three writers |
| 3 | `document_keys` rows, by `object_key` | `FOR UPDATE` | `seal`/`open` (`key-service-originals`), `DELETE /v1/originals` and `DELETE /v1/documents` (`key-service-delete`) |
| 4 | `pii_mappings` rows, by `pseudonym` | inserted `ON CONFLICT DO NOTHING` by `pseudonymise`; `FOR UPDATE` by a deletion | `pseudonymise` (`key-service-pseudonymise`); `DELETE /v1/documents` (`key-service-delete`) |
| 5 | the `key_lifecycle_events` chain lock (key 4783) | `pg_advisory_xact_lock` | a writer that records a key-lifecycle event (`key-service-delete`, first writer of that chain) |
| 6 | the `access_audit` chain lock (key 4782) | `pg_advisory_xact_lock` | `append_access`, last -- the audit is the terminal leaf, nothing is taken after it (`key-service-pseudonymise`) |

`key-service-pseudonymise` (this change) takes rows 1, 2, 4 and 6: it holds
the registry lock for the whole batch (bounded by
`KEYSERVICE_PSEUDONYMISE_MAX_ITEMS`), records or checks the
`known_documents` row under it, inserts `pii_mappings` rows under it too
(no separate buffering step is needed here, unlike wordsworth's chain lock:
the registry lock is already held before any mapping row is written), and
takes the audit lock last, after the registry lock is released by commit.

Row 5's trigger-corrected key is 4783, not the skeleton's `AccessAudit`
docstring value of 4772: that number belongs to wordsworth's own
key-lifecycle stream (`key_audit_pg.py`), in wordsworth's database, and was
a placeholder in the skeleton build. `key-service-delete`, the first writer
of the service's own key-lifecycle chain, corrects the docstring.

### The cutover copy

`wordsworth-cutover-copy` (`key-service-cutover-copy`) is the one process
that holds both databases open at once, but never one transaction spanning
both — each side's locks stay inside that side's own order, above. On the
service's side it takes the registry lock (4781) first, for the whole copy
and its verification, and the key-lifecycle lock (4783) only once, for its
own `cutover_copied` event, last — the same row 5 as every other writer of
that chain. On wordsworth's side the read that the copy and its checks run
against takes no lock (one `REPEATABLE READ` snapshot); only the
`cutover_copied` event appended on success takes a lock, the key-lifecycle
lock (4772) `key_audit_pg.append` always takes, in a second, short
transaction opened after the read-only one closes. That append happens while
the service's transaction is still open (design.md: append the service's
event, append wordsworth's, commit the service, commit wordsworth), so the
command holds 4781 and 4783 in one database while it waits for 4772 in the
other. It cannot deadlock: advisory locks are per database, and no other
process holds a lock in both.

## Testing a lock order

The race tests hold one side at a known point with a `threading.Event`, start
the other, and wait until PostgreSQL reports a session waiting on a lock
(`tests/race_setup.py`, `wait_for_a_lock_waiter`) before letting go -- a
fixed interleaving, no sleeps to tune. `tests/test_mapping_write_order.py` does it for the
mapping rows, `tests/test_mapping_buffer.py` pins what commits, savepoints
and `close` do with buffered rows, and `tests/test_lock_chain_flush.py`
shows the flush in `audit.lock_chain` keeping a pending row change out from
under the chain lock. `tests/test_row_before_chain.py`
holds a row, lets the writer under test wait for it, and then appends an
audit record from the holder: a writer that took the chain lock first turns
that into a deadlock.
