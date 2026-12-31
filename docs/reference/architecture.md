---
status: draft
last_reviewed: 2026-12-31
---

# Architecture reference

Distilled from the [README](../../README.md) and the project brief. Migrated
without a content review, so this page is `draft`; a real review promotes it to
`current`.

## Pipeline

wordsworth is a single linear pipeline:

```
ingest → text extraction (pdfium) → anonymize/pseudonymize → store → index → hybrid search → rank
```

Text extraction is the single `positioned_text` function (pypdfium2,
`text_source` `pdfium-v1`): profiling, detection, the stored text, the index
text and the anonymised-PDF box map all read it, so a value detection finds
cannot fail to exist in the text the box map searches
(pdf-redaction-locate). pdfium is not thread-safe, so every use of it runs
under one lock per process (`pdfium_lock.py`, #671).

What a consumer does with the documents afterwards is out of scope — wordsworth
is the engine. Reference case: Woo-request handling for a Dutch municipality.

## Invariants

- **No clear PII toward the search index.** Anonymization is irreversible;
  pseudonymization is controlled and reversible and sits *before* indexing.
- **Append-only, hash-chained audit trail** over every transformation, from day
  one; PostgreSQL. No `UPDATE`/`DELETE` on audit records. The audit table is the
  document state machine — `documents.current_state` is derived from the latest
  audit record, never stored as a mutable column. There is no separate workflow
  engine.
- **Deleting a document deletes its content, never its row.** `deleted` is a
  state like any other, terminal and reachable from every state (including
  `superseded`) — there is no restore path. The `documents` row and every
  earlier audit record stay, because the audit table's `document_id` is a
  non-null foreign key and the trail never deletes a record; what goes is the
  stored object, the original scan of a document recovered by OCR, the
  stored text, the pseudonyms, the mappings, the index entry and the grants.
  The one `deleted` audit record holds ids and counts only, written in the
  same transaction as the removal — see
  [deleting documents](../how-to/deleting-documents.md).
- **A failed embedding is a hard error, never a silent fallback.** No silent
  fallbacks anywhere. A transport failure (the embedding service unreachable,
  timed out, a 5xx, a response cut off) is retried within the bounded retry
  budget first — with two Ollama instances the retry usually reaches the other
  one — and is a hard error after it. That holds for a document's embedding at
  ingest and for a query's (`hybrid_search`: `/hybrid`, console search, `/ask`).
  A bad embedding is never retried. Every retry is a JSON log line
  (`"event": "retry"`, and `"retry_exhausted"` when the budget runs out) naming
  what was retried and the exception's class, never its message: a message can
  quote the document. Every state transition is a JSON line too (`"event": "transition"`,
  at INFO). The api prints both to stderr; until 2026-09-26 nothing attached a
  handler, so transitions were written and never seen.
- **No cloud APIs in the critical path.** Embeddings and any LLM run locally.
- **Driver/protocol pattern for every adapter** (anonymization, key/mapping
  store, object storage, search, embeddings).
- **Born-digital only for the PoC.** Scanned PDFs move to `unprocessable_ocr` in
  the audit trail; OCR is MVP-backlog.
- **Files ≤ 200 lines.**

## Stack

- Python 3.12+, managed with `uv` (never `pip`); FastAPI; pydantic v2.
- PostgreSQL. S3-compatible object storage (Ceph RGW target, SeaweedFS PoC).
- OpenSearch for BM25 (phase 3) and dense + hybrid/RRF (phase 4).
- Local inference: Ollama (bge-m3) for embeddings; GLiNER/Presidio via
  OpenAnonymiser for PII detection.

## Storage

Original PDFs are sealed under their own data key before they reach the
object store ([ADR-0008](../explanation/adr/0008-envelope-encryption-of-originals.md)):

- **Format.** A sealed object carries a versioned header (`WWENC`, a version
  byte, the 12-character data-key id, a 12-byte nonce) followed by
  AES-256-GCM ciphertext. The associated data binds the ciphertext to the
  object key and the key id — never the document id, because one object can
  belong to more than one document over its life (a superseded copy, a
  re-ingest after deletion). `src/wordsworth/originals_envelope.py` holds
  `seal`/`open` and the header; nothing else.
- **`document_keys`.** One row per sealed *object* (not per document — an
  OCR-recovered document has a scan and an OCR'd PDF, each with its own key),
  holding the data key wrapped by a KEK in OpenBao Transit. The KEK is named
  per pseudonymisation domain (`src/wordsworth/document_keys.py`,
  `DocumentKeys`), so a KEK-per-organisation is a configuration change, not a
  rewrite. The unwrap cache is bounded in size and time (`key_cache_ttl`), so
  a revoked or rotated KEK takes effect within that window. A *destroyed* key
  takes effect at once: every unwrap, also a cache hit, reads the key row and
  uses a cached key only while a row with the same key id exists. Deleting a
  document deletes the key rows of the objects it ends the last claim on
  (`src/wordsworth/deletion_keys.py`, crypto-shredding).
- **`OriginalsStore`** (`src/wordsworth/originals_store.py`) is the only way
  an original is written or read: `put_original` never mints a second key for
  an object and never overwrites bytes a document can still read (its result
  is a `PutResult` — `WROTE`, `UNCHANGED` or `LEGACY` — with no boolean
  value, so a caller cannot accidentally delete a legacy object after a
  failed commit); `get_original` opens a sealed object or returns a legacy
  plaintext object as it is.
- **The plain `ObjectStore.get` refuses a sealed object**, raising
  `SealedObjectError`, so ciphertext can never reach a caller expecting a PDF
  by accident. The unguarded `get_raw` exists for the three callers that need
  the sealed bytes or the header: `OriginalsStore`, `put_original`'s own
  inspection, and the orphan sweep below.
- **`wordsworth-sealed-orphans`** (`src/wordsworth/sealed_orphans.py`) removes
  sealed objects older than one hour that open under no key row — the result
  of a database transaction that rolled back after the object was already
  written (S3 and Postgres cannot share one transaction). Dry-run by default;
  see [the how-to](../how-to/sealed-orphans.md).
- **Ingest order and the running service.** `write_original` is called from
  inside `pipeline.ingest`, after the document is registered: the row exists
  before the object is sealed, so a rollback after a failed write deletes only
  the object this call wrote (`originals-ingest-write`). Every reader --
  `pipeline.process`, `pipeline.reanonymize`, OCR recovery's input read, and
  the anonymised/reveal PDF routes -- opens an original through `read_original`,
  never a plain `store.get` (`originals-ingest-readers`). `serve.build_app`
  wires one process-lifetime `OriginalsStore` as `store` for the API, in both
  pseudonymisation modes, and the CLIs (`ingest_corpus.py`, `ingest_manifest.py`)
  get the same thing from `originals_io.originals_from_config`
  (`originals-ingest-switch`) -- so every new original is sealed. This is the
  code path only: a wordsworth image reaches the cluster through a digest bump
  in homelab, and new originals are sealed in production only after that bump
  (see [the how-to](../how-to/originals-encryption.md) for the deploy
  precondition). The OCR write (`recovery.recover`) is the one exception --
  it still writes the OCR'd PDF as a plain object, read back through
  `read_original`'s legacy-plaintext path -- until `originals-ocr-sealed`
  seals it too.

## The key-service seam

ADR-0009 moves the keys, the encrypted mapping and the token registry
behind their own process. `key-service-cutover-seam` ships the interface
wordsworth asks of either, `wordsworth.key_operations.KeyOperations` —
`pseudonymise(document_id, domain, items)`, `open_original(document_id,
object_key, purpose)` and `delete_document(document_id)` — with two
drivers: `InProcessKeyOperations` over today's `Pseudonymizer`/
`DurableKeyProvider`/`OriginalsStore` stack, and `ServiceKeyOperations`
over the key service's `/v1` routes. Driver selection is
`WORDSWORTH_KEY_OPERATIONS` (`inprocess`, the default, or `service`; see
[the key-service how-to](../how-to/key-service.md)). No caller is wired to
the interface yet — production behaviour is unchanged until
`key-service-cutover-operations`.

**Not `KeyProvider`/`MappingStore`.** Those hand key material and
ciphertext straight to the caller (`key.material`, `mapping.ciphertext`) —
a service driver must never return either (ADR-0009: only reveal returns a
clear value), so neither interface could grow a service implementation
without a method that raises on half its surface, which is a fallback in
disguise. `KeyOperations` is built from operations instead: what a caller
asks a key authority to *do*, never what it *holds*.

**The transaction contract differs by driver**, not by caller code: the
in-process driver works inside the caller's own session and commits
nothing itself (a caller's rollback undoes it); the service driver commits
on its own side before it answers, so a caller's later rollback cannot
undo it. `openspec/changes/key-service-cutover-seam/design.md` lists
everything else the two drivers are known to differ on and that the
contract tests therefore assert separately rather than compare.

## Maintenance mode

The migration (`key-service-cutover-copy`) copies key state into
the key service and verifies the copy; a write of that state during the copy
would make the copy inconsistent. `wordsworth.maintenance` holds the state
(the latest `maintenance_entered`/`maintenance_left` event in
`key_lifecycle_events`, read fresh on every check, no cache) and the shared
check, `refuse_if_on`.

Over HTTP, `MaintenanceGate` (`wordsworth.read_gate_maintenance`, re-exported
as `read_gate.MaintenanceGate`) is a declared gate like the caller-right
gates: while maintenance is on it answers 503 with `Retry-After: 60` and a
detail naming maintenance. On the three uploads it is declared **last**, after
the route's caller-right gate, so a caller that gate would refuse anyway still
gets its own 403. On the role, grant and console writes it is declared first:
while writes are paused everybody gets the 503. `GateFirst` runs it, like the other declared gates, before FastAPI
reads the request body, so a paused upload is never spooled. An app-level
handler, `@app.exception_handler(maintenance.MaintenanceOn)`, maps the same
exception to the same 503 when it is raised from inside a route body instead.

Nineteen routes pause this way: the three uploads (`POST /ingest`,
`POST /reprocess`, `POST /datasets/pseudonymize`), the two deletions
(`DELETE /documents/{document_id}`, `DELETE /dossiers/{dossier_id}`), the six
role and group-role writes (`POST /roles`, `PUT /roles/{name}/types`,
`POST /roles/{name}/deactivate`, `POST /roles/{name}/activate`,
`PUT /group-roles/{group}/{role}`, `DELETE /group-roles/{group}/{role}`), the
two grant writes (`POST /grants`, `POST /grants/{grant_id}/revoke`) and the
six console role and share writes (`POST /console/roles`,
`POST /console/roles/switch`, `POST /console/group-roles`,
`POST /console/group-roles/delete`, `POST /console/share`,
`POST /console/shares/{share_id}/revoke`) — the same database
`key-service-cutover-copy`'s migration copies and verifies. Deletion is
paused too, so the migration's verification needs no tolerance for a
deletion mid-copy.

Not paused, on purpose: every GET, reveal and `reveal.pdf`, feedback, topics,
topic labels, summaries, the console's topic and combination writes, console
login, and the console's `GET /roles` page — none of them touches the state
the migration copies.

On the three uploads the caller's right is checked by a declared gate before
the maintenance gate runs, so an unauthorised caller still gets its own 403.
On the other fourteen the caller's right is checked in the body (or, for the
two deletions, in `gates.delete` called from the body), so the maintenance
503 comes first there and tells an unauthorised caller only that writes are
paused.

Reads stay up throughout — nothing but a paused write checks the state, so a
read never pays for the query. Because the state is read fresh on every
check, every replica follows the moment it is switched, without a restart.
The inventory (`tests/route_rows.py`) declares each paused route with
`Row.paused=True`, checked both ways against `read_gate.declares_maintenance`
by `tests/test_route_inventory_paused.py`.

The command-line writers pause the same way, outside any route:
`backfill_pseudonyms.py`, `ingest_corpus.py` (and `ingest_manifest.py`, its
`--manifest` path), `delete_cli.py` and `seal_originals.py` call
`maintenance.refuse_if_on_factory` before the first write of a run and again
before each unit (a document or object), outside any per-item
`try`/`except` -- the per-unit check must not become one document's failure.
Each of their `main` turns `MaintenanceOn` into its message on stderr and
exits 75 (`EX_TEMPFAIL`); a `--dry-run` writes nothing and is not refused.
`reprocess.py` has no `main` -- reached only through `POST /reprocess`, its
`run` raises `MaintenanceOn` and the app-level handler above answers with the
same 503. Not guarded: `ingest_existing.py` (reached only through
`POST /ingest`, already paused there) and the commands that write no key,
mapping, registry, role, group-mapping or grant row.

## Configuration

- **Secrets** via SOPS+age or OpenBao only — never hardcoded, never client-side,
  never a commercially licensed store.
- **License:** MIT. All code and dependencies must be license-compatible;
  AGPL is rejected where it would infect distribution.
- **Banned dependencies:** `anonypy`; MinIO (open-source edition deprecated
  April 2026 — use Ceph RGW or SeaweedFS behind the S3 seam); CyberArk/Conjur.
- **Originals KEK** (ADR-0008, next to `WORDSWORTH_TRANSIT_KEK` and
  `WORDSWORTH_KEY_CACHE_TTL`): `WORDSWORTH_ORIGINALS_KEK` names the Transit
  KEK that wraps original-document data keys (default: the same KEK as the
  pseudonymisation keys); `WORDSWORTH_ORIGINALS_KEK_BY_DOMAIN` is an optional
  JSON object (domain → KEK name) overriding it per pseudonymisation domain —
  the lever that turns a KEK-per-organisation into a configuration change.
  `WORDSWORTH_DOCUMENT_KEY_CACHE_SIZE` bounds the unwrap cache's entry count
  (default 1024); its time bound is the existing `WORDSWORTH_KEY_CACHE_TTL`.

## Working on this

`uv run ruff check src/ tests/` before opening a PR. Deliberately narrow — `F` and
`E9`, real errors only, no style. A linter that argues about taste gets switched
off, and then it never catches the things it is for: its first run found a
protocol stub that had landed inside an implementation class and shadowed it,
and a test whose comment claimed a sanity check it did not make.

One token, one place that reads it: `pseudonymizer.label_of()`. The same
`[LABEL:hash]` parse used to live in four places, and a change to the token shape
would have found three of them.

## Reused components

- [OpenAnonymiser](https://github.com/ConductionNL/openanonymiser_light)
  (EUPL-1.2) — anonymization adapter (Presidio + GLiNER + deterministic regex;
  BSN elfproef, IBAN mod-97). EUPL is fine here precisely because it is reached
  over HTTP as a deployed service and never linked in: that is what keeps the
  MIT invariant intact.
- [zeef](https://github.com/MWest2020/zeef) (MIT) — ranking (local Ollama
  embeddings, cosine, UPGMA clustering, append-only audit-JSONL).
