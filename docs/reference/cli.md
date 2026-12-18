---
status: draft
last_reviewed: 2026-11-15
---

# CLI reference — `wordsworth`

`wordsworth` (alias `wordsworthctl`) is a dependency-free client for the
Wordsworth HTTP API. It lives in `src/wordsworth/client.py` and uses only the
Python 3 standard library, so it runs on any machine with Python 3 — you do not
need to install the `wordsworth` package or its dependencies. This makes it the
tool of choice on a machine that only reaches the API over the network (e.g. to
ingest a corpus).

## Install

Put it on `PATH` as `wordsworth` (and `wordsworthctl`):

```bash
scripts/install-cli.sh [--url <api-base-url>] [--bin-dir <dir>]
```

- `--url` bakes a default API base URL into the installed copy, so
  `wordsworth health` works with zero configuration. The `WORDSWORTH_API_URL`
  environment variable still overrides it.
- `--bin-dir` defaults to `~/.local/bin` (ensure it is on your `PATH`).

No package install is required — the script just copies the single stdlib file.
If the `wordsworth` package *is* installed (`uv sync` / `pip install`), the
`wordsworth` and `wordsworthctl` console scripts are provided too.

## Configuration

Set the API URL once, persistently, so you don't repeat `--url`:

```bash
wordsworth config --url https://wordsworth-api.tail8f7877.ts.net    # also --batch, --timeout
wordsworth config --show                              # print current config
```

This writes `~/.config/wordsworth/config.yaml` (override the path with
`$WORDSWORTH_CONFIG`) — a flat `key: value` file (`url`, `batch`, `timeout`),
parsed with the standard library (so still no dependencies; it is a small YAML
subset, not full YAML). `install-cli.sh --url` writes it for you.

The API base URL is resolved in this order:

1. `--url <url>` on the command line
2. `$WORDSWORTH_API_URL`
3. `url` in the config file
4. built-in default `http://localhost:8000`

`--batch` / `--timeout` resolve as: flag → config file → built-in default.

### API key

An installation with caller authentication on (see
[API-key authentication](../how-to/api-auth.md)) refuses every request except
`health` without a key: `HTTP 401`. Give the client its key in one of two ways;
it is then sent as the `X-API-Key` header on every request:

1. `$WORDSWORTH_API_KEY` — preferred. Set it for the session without the key
   ever appearing in a command line, e.g. from your secret store (SOPS,
   OpenBao) or typed at a hidden prompt:
   `read -rs WORDSWORTH_API_KEY && export WORDSWORTH_API_KEY`.
2. `api_key: <key>` in the config file. Add that line by hand and keep the file
   private (`chmod 600 ~/.config/wordsworth/config.yaml`).
   `wordsworth config --show` reports `api_key: (set, not shown)`, and
   rewriting the file with `wordsworth config --url …` keeps the key.

There is deliberately **no `--api-key` flag**: a key on the command line lands
in shell history and is visible to every user on the machine in the process
list. The environment variable wins over the config file.

The key must be printable latin-1 with no whitespace inside (leading and
trailing whitespace is trimmed). Anything else, typically a second line picked
up from `$(cat keyfile)`, is refused before any request with exit code 2 and a
message naming where the key came from, not the key itself.

The client never prints the key. Errors name the URL and the status, and the
hint line depends on whether a key was sent:

- `HTTP 401` without a key: set `$WORDSWORTH_API_KEY`. With a key: the key was
  not accepted (wrong or retired key for this installation).
- `HTTP 403` with a key: the key was accepted, but its caller may not do this
  (for instance a label outside `WORDSWORTH_GRANT_ISSUER_LABELS` revoking a
  grant). Without a key: refused, and no key was sent.

`ingest` stops at the first 401 or 403 instead of marking every batch failed.

**Use the https URL directly.** The key is never re-sent when the API answers
with a redirect, to any host, so it cannot be carried off by one. The flip side:
an `http://` URL that redirects to `https://` ends in a 401, and the hint then
names the URL it was redirected to. The client also warns on stderr when a key
is about to go to a plain `http://` URL other than localhost, because the key
would go out in clear.

## Commands

Every console script in `pyproject.toml` is started in its own interpreter by
`tests/test_entry_points_import.py`. That test exists because an import cycle
kept `wordsworth-ingest` (the batch-ingest Job) from starting between
2026-09-22 and 2026-09-24, invisible to a test suite that runs in one process.

| Command | Description |
| --- | --- |
| `wordsworth health` | Check the API is up (`GET /health`). |
| `wordsworth ingest <path>` | Upload a PDF file, or every PDF under a directory, to `POST /ingest`. |
| `wordsworth search <query> [--size N]` | Lexical (BM25) search (`GET /search`). |
| `wordsworth hybrid <query> [--size N]` | Hybrid BM25 + vector relevance search (`GET /hybrid`). |
| `wordsworth ask <query> [--k N]` | RAG answer with citations via the local LLM (`GET /ask`). |
| `wordsworth state <document-id>` | Pipeline state of a document (`GET /documents/{id}/state`). |
| `wordsworth meta <document-id>` | Full metadata: duration, PII counts, step trail (`GET /documents/{id}`). |
| `wordsworth config [--url … --batch … --timeout …] [--show]` | Show or set persistent defaults. |

### `ingest`

```bash
wordsworth ingest <file-or-directory> [--all] [--batch N] [--timeout SECONDS]
```

- Walks a directory **recursively**; by default only `*.pdf`, or `--all` for
  every file.
- Uploads in batches of `--batch` files per request (default 25). On slow
  (CPU-only) deployments use a smaller batch, e.g. `--batch 5` or `--batch 1`, so
  each request stays short.
- Prints a per-file line — `filename: state`, with the processing duration and
  non-zero PII counts on success (e.g. `2130276.pdf: indexed (1.8s, bsn=1
  person=2)`), or the error class on failure — and a final `X/Y indexed, Z failed`
  summary. A file that fails does **not** abort the batch. Exit code is
  non-zero if any file failed or was not ingested, and whenever the run
  ended on a `503`, also when that `503` reported every file as finished.
- **A `503` is the server, not the files.** The API answers `503` when it is
  busy or a service it needs is away; the one it sends itself is `key service
  unavailable`, which stops that HTTP batch early (see
  `docs/reference/ingest.md`). The client retries the batch up to `--retries`
  times (default 3), waiting the server's `Retry-After` when it sends one (at
  most 60 s) and otherwise 3 s, 6 s, 12 s … up to 30 s. If the last attempt is
  still a `503`, the run stops there: later batches are not sent. Files the
  last `503` reported as finished are printed and counted as usual; every
  other file is printed as `NOT INGESTED (server busy)` and counted in the
  summary as `N not ingested (server busy)`, not as failed. Run the same
  command again later: files already indexed come back as `skipped`.
  Of a `503` body the client reads at most 64 KB, and nothing from it is
  printed as sent: `detail` and every per-file field (`filename`, `state`,
  `error`, the names in `counts`) lose their escape sequences, control
  characters and bidi overrides and are cut to a fixed length; a `duration_ms`
  or a count that is not a number is dropped. A `503` can come from anything
  between the client and the API.
  Any other `5xx` or a dropped connection is still retried and then reported
  as a failed batch, and the run goes on with the next batch
  ([#403](https://github.com/MWest2020/wordsworth/issues/403)).
- The pipeline is **PDF-only**; non-PDF files come back as `error`.

## `wordsworth-ingest`

The batch-ingest Job (`src/wordsworth/ingest_corpus.py`), not the HTTP API.

```bash
wordsworth-ingest --corpus-dir ./corpus --dossier "zaak-a"
wordsworth-ingest --corpus-dir ./corpus --dossier "zaak-a" --manifest ./corpus/manifest.jsonl
```

`--manifest` is the stricter, provenance-proving path (see
`docs/reference/ingest.md`): an unlisted or sha256-mismatched file aborts the
whole run before anything is ingested, each document's provenance is read
back from the audit record after it is ingested, `check.json` next to the
manifest must pass, and `WORDSWORTH_BACKEND_ENV=homelab` is required. Without
`--manifest`, behaviour is unchanged.

Both forms exit non-zero and print `key service unavailable` on stderr when
the key service refuses, and do not go on to the next file — unlike a parse
or anonymize failure, which is reported per file while the run continues.
In maintenance mode both forms exit 75 and print the maintenance message on
stderr instead of starting a new file ([maintenance mode](architecture.md#maintenance-mode)).

## `wordsworth-dossier-uit-herkomst` and `wordsworth-dossier-hernoem`

Correcting a classification, without guessing.

```bash
wordsworth-dossier-uit-herkomst herkomst.jsonl --weg-uit "corpus-2026-09" --dry-run
wordsworth-dossier-hernoem "corpus-2026-09" "Gooise Meren Woo-publicatie 2022"
```

`uit-herkomst` puts each document into the dossier its **recorded provenance**
names — `scripts/eval/fetch_woo_corpus.py` writes one line per document with the
source URL and the decision it belongs to. A document with no provenance entry is
**not assigned** and is counted. A classification derived from a date or a text
pattern is one nobody can retell afterwards, and that is worse than none.

Both commands **update the search index**, because the dossiers live there per
document: a membership the index does not know about is a document a scoped
search cannot reach. They update *only* that field — writing the whole document
back drops the embedding of any caller who forgets `vector=`, which is exactly
what cost 770 documents their vectors on 2026-09-18.

A document that is not in the index at all is **reported, not created**. It never
got through the straat, and indexing it here would bury that under this.

`--weg-uit` removes them from a dossier they were wrongly placed in, once they
are somewhere else. If that leaves documents belonging nowhere at all, the count
is reported — such a document is invisible to every scoped search, and the moment
it happens is the moment someone can still act on it.

`hernoem` moves no document: the identity is the dossier, not the word used for
it.

The provenance file may contain duplicate lines — the fetcher opens it with
`append`, so running it twice duplicates every entry. Both commands key on the
filename, so that is harmless; it is only a reason not to count lines.

## `wordsworth-access-preflight`

Reports the grants that go inert once callers are identities instead of key
labels, and changes nothing.

```bash
wordsworth-access-preflight
```

A grant names who may reveal and the caller must be that recipient. A recipient
that is a key label stops matching anybody the moment callers are people. Run
this **before** switching, not after — see
[access identity](../how-to/access-identity.md).

## `wordsworth-backfill-dossier`

Places documents that predate dossiers into one named dossier, so a scoped search
can still reach them.

```bash
wordsworth-backfill-dossier "corpus-2026-09" --dry-run
wordsworth-backfill-dossier "corpus-2026-09"
```

A scoped search answers only from the dossiers in scope, so documents belonging
to none are invisible — and every document ingested before dossiers existed
belongs to none. A scope that makes the existing corpus unfindable is not a
migration but a loss.

Name them for where they came from rather than pretending they were a case. They
arrived as one corpus, in one go.

It also **updates the index**, because the index holds the dossiers per document:
a membership the index does not know about is a document a scoped search still
cannot reach, and then the command would not have done the one thing it exists
for. `--no-index` skips that and says plainly that a reindex stays due.

`--dry-run` does **not** touch the index. The database can be rolled back; the
index cannot. The first dry run against production wrote 770 documents before
this was fixed, which made "dry" a lie.

Run it **after** deploying the new code, not before: in between, the existing
documents are in no dossier while the new code already requires a scope.

## `wordsworth-dedupe`

Retires every document that is a copy of an object another document already is
(one-document-per-object). The oldest registered copy of each object survives;
the others become `superseded`, leave the search index and their dossiers
(each removal recorded, actor `dedupe`), and pass on any dossier only they were
in.

```bash
wordsworth-dedupe                                   # dry run: what it would do
wordsworth-dedupe --apply --expect-copies 173 --expect-memberships 173 \
                  --expect-index-entries 159
```

`--apply` refuses to start without the numbers you expect, and stops before
changing anything if the database says otherwise: a cleanup that finds more
than it was sent for has found something nobody looked at. Index entries can
only be counted by removing them, so that number is checked afterwards and a
difference sets exit code 1. It commits one object at a time, so it never holds
a long transaction on `documents`. A rerun finds nothing left to do.

Since release 2 the database refuses a second live document for the same
bytes (`uq_documents_live_object_key`), so on a current database a dry run
finds nothing. On one that still holds copies, `wordsworth-init` fails when it
tries to create that index: run this command first.

A retired copy is not deleted: its audit trail requires the row. It still
answers `GET /documents/{id}/state` with `superseded` and `superseded_by`, and
reveal on it is refused with the survivor's id. Actually deleting a document —
removing it, not retiring it — is `wordsworth-delete`, below.

## `wordsworth-delete`

Removes a document's content: the stored object, its text, its cached
redacted PDFs and box map (`renders_removed`, `box_maps_removed`), its
summary (`summaries_removed`), its pseudonyms, its mappings, its search-index
entry and its grants. The `documents` row and its audit trail stay — the trail
is append-only, the same reason a superseded copy keeps its row. There is **no undo**.

```bash
wordsworth-delete <document-id> [<document-id> ...] --actor <who> [--dry-run]
```

`--actor` is required and is checked the same way the API checks a caller:
only role `beheerder` (held via an active, unexpired grant naming it) or a
label in `WORDSWORTH_GRANT_ISSUER_LABELS` may delete. Any other actor is
refused and nothing is removed. In maintenance mode it exits 75 and prints
the maintenance message on stderr instead
([maintenance mode](architecture.md#maintenance-mode)).

`--dry-run` reports the counts it would remove, using the exact same code
path, and stops before the first removal — no store, index or database
change, and no `deleted` record. Each named document commits on its own, so a
failure partway through a multi-document run leaves only the untouched ones
for a rerun to finish; removing what a previous run already removed is a
no-op. A rerun over an already-deleted document still removes a leftover
render, box map or summary, and records that as one `remove-renders` audit
record with `{actor, renders_removed, box_maps_removed, summaries_removed}`
([deleting documents](../how-to/deleting-documents.md)).

Each result carries `keys_destroyed`: the number of data keys of sealed
originals the deletion destroyed (crypto-shredding), or with `--dry-run`
would destroy. It is 0 for a legacy plaintext original, 2 for a document
recovered by OCR (the scan and the OCR'd PDF), and 0 when another document
that is not deleted still claims the object (a superseded copy). The command
needs no key service for it: the key rows are deleted with SQL.

Each result also carries `original_scan`: the number of original scans
removed (or, with `--dry-run`, that would be). A document recovered by OCR
keeps its uploaded scan next to the OCR'd PDF; the deletion removes it too,
unless another document that is not deleted still claims it. It is 0 for a
document that was never recovered, and `object` keeps its 0/1 meaning for
the document's own object. Run again on a document deleted before this
existed, it removes a scan left behind and records `remove-original-scan`.

```json
{"dry_run": true, "results": [{"document_id": "…", "object": 1, "original_scan": 1, "text": 1,
  "renders_removed": 1, "box_maps_removed": 1, "summaries_removed": 1,
  "pseudonyms": 3, "mappings": 3,
  "index_entries": 1, "grants": 0, "keys_destroyed": 1}]}
```

Run again on a document that is already deleted, it destroys a key row left
behind (documents deleted before crypto-shredding) and records `destroy-key`;
see [deleting documents](../how-to/deleting-documents.md).

### `--dossier`

```bash
wordsworth-delete --dossier <dossier-id> --actor <who> [--dry-run]
```

Deletes a dossier instead of named documents — mutually exclusive with the
positional document ids. Removes the dossier's memberships, its topics and
the dossier row; a member document is deleted only if it belongs to no other
dossier, otherwise only its membership of this one goes. `--actor` and
`--dry-run` are checked and behave the same way as above; the dry run reports
which documents would be deleted, which would only be released, and the
number of topics (`topics`) that would be removed; the output of a real run
carries the same `topics` count. `keys_destroyed`, `original_scan`,
`renders_removed`, `box_maps_removed` and `summaries_removed` are sums over the deleted members (what they would lose,
with `--dry-run`); released members keep theirs.

```json
{"dry_run": false, "results": [{"dossier_id": "…", "deleted": ["…", "…"],
  "released": ["…"], "topics": 4, "keys_destroyed": 2, "renders_removed": 3,
  "box_maps_removed": 2, "summaries_removed": 2, "original_scan": 1}]}
```

See [deleting documents](../how-to/deleting-documents.md) for what goes, what
stays, and `DELETE /documents/{id}` / `DELETE /dossiers/{id}` over the API.

## `wordsworth-maintenance`

Turns maintenance mode on or off, or reports its state. A server-side console
script, run where wordsworth's database is reachable, like `wordsworth-delete`
— `wordsworth` itself is the stdlib HTTP client with no database access, so
this is not a `wordsworth` subcommand.

```bash
wordsworth-maintenance on --actor <who>
wordsworth-maintenance off --actor <who>
wordsworth-maintenance status
```

**In maintenance the paused HTTP write routes answer 503 with
`Retry-After: 60` (see [maintenance mode](architecture.md#maintenance-mode));
in maintenance `wordsworth-ingest` (also `--manifest`), `wordsworth-delete`,
`wordsworth-backfill-pseudonyms` and `wordsworth-seal-originals` stop with
exit 75 and the message on stderr; a `--dry-run` still reports.** The
state is derived from the key-lifecycle audit stream (no cache, no new
table), so every replica follows at once. `--actor` is required for `on` and
`off` and is recorded as the event's actor; there is no further role check —
whoever can run this already holds wordsworth's database credentials.

`on` and `off` commit and exit 0 even when the state already was the one
asked for; a repeated `on` (or `off`) then writes no second event, and the
printed line says so with `"wrote": false`:

```json
{"maintenance": "on", "since": "2026-11-29T12:00:00+00:00", "actor": "mark", "wrote": false}
```

`status` prints the same shape without `wrote`:

```json
{"maintenance": "off", "since": null, "actor": null}
```

A usage error (for example `on` without `--actor`) exits 2 and writes
nothing.

## `wordsworth-cutover-copy`

Copies wordsworth's key state (`key_vault`, `pii_mappings`, `document_keys`,
the pseudonym registry, and a domain-and-tombstone record per document) into
the key service's database, and verifies the copy. See
[Copying wordsworth's key state](../how-to/key-service.md#copying-wordsworths-key-state)
for the order to run the three modes in.

```bash
wordsworth-cutover-copy rehearse --actor <who>
wordsworth-cutover-copy copy --actor <who>
wordsworth-cutover-copy verify
```

**Settings read**: `WORDSWORTH_DATABASE_URL` and wordsworth's own
`WORDSWORTH_OPENBAO_*`/`WORDSWORTH_TRANSIT_KEK` (mappings) and object-store
settings (originals); `KEYSERVICE_DATABASE_URL` and the service's own
`KEYSERVICE_OPENBAO_*`/`KEYSERVICE_TRANSIT_KEK`. A missing or empty setting
refuses (exit 2) and names the variable, never its value.

**`copy`** refuses (exit 2, nothing written) when maintenance mode is off,
or when any of the five tables it writes already holds a row on the
service's side — the message names the tables and their counts. Once those
preconditions pass, it copies, verifies, and commits only when every check
passes; a failed check leaves the service's tables empty and wordsworth
unchanged (exit 1). A successful `copy` appends a `cutover_copied` event to
each side's own key-lifecycle stream.

**`rehearse`** runs the same copy and the same checks, always rolled back on
both sides — it needs no maintenance window. **`verify`** runs the same
checks against a copy that already exists, read-only on both sides.

The JSON report on stdout, the same shape for every mode:

```json
{"mode": "copy", "committed": true,
 "checks": [{"name": "counts", "checked": 7, "failed": 0}, "..."],
 "unsealed_key_rows": 1,
 "tables": {"known_documents": 3, "key_vault": 2, "pii_mappings": 4,
            "document_keys": 2, "document_tokens": 4},
 "window": {"wordsworth_seq": 12, "service_seq": 1}}
```

A failed check instead reports `"committed": false` and `"failed_checks"`,
naming the checks that failed, never a row's value, token or key. Nothing
else is printed; logging carries ids and counts only.

| Exit | Meaning |
|---|---|
| 0 | every check passed (and `copy` committed) |
| 1 | a check failed, or the final commit split between the two databases |
| 2 | refused before copying: a setting missing, the same database, maintenance off, or a target table not empty |

## `wordsworth-release-deleted-keys`

Releases the `object_key` of documents deleted before
`deleted-document-releases-object-key`: a deletion now does this itself, in
the same transaction as the `deleted` record, but a document deleted before
that change still carries its real key. **Run this once after deploying that
change.**

```bash
wordsworth-release-deleted-keys            # dry run: what it would release
wordsworth-release-deleted-keys --apply    # actually release them
```

`--apply` releases exactly the documents the dry run listed, one `release-key`
audit record per document. Idempotent — a released document is not found
again — and it never touches a document that is not, right now, `deleted`.
See [deleting documents](../how-to/deleting-documents.md) for what releasing a
key means and why re-ingesting the same bytes afterwards registers a new
document.

## `wordsworth-backfill-passages`

Gives every indexed document a vector per passage (200-word windows every 150
words, `wordsworth.passages`), so hybrid search can rank a document by its best
passage instead of one vector for all of it (change
`long-documents-rank-fairly`).

```bash
wordsworth-backfill-passages            # --workers 2 (one per Ollama instance)
```

New and reprocessed documents get passages when they are indexed; this fills in
the ones indexed before. It only sets the `passages` field (a partial update),
never the text or the document vector. It asks the index what is still missing,
so a stopped run resumes. A document with no text, or whose embedding fails
after the retry budget, is set aside and counted; exit code 1 if any failed.

Switch search over only when it is done: `WORDSWORTH_HYBRID_KNN=passage`. A
document without passages is invisible to the passage kNN half.

## `wordsworth-backfill-filenames`

Gives existing documents back the name their file arrived under, by content hash.

```bash
wordsworth-backfill-filenames /data/corpus --dry-run
wordsworth-backfill-filenames /data/corpus
```

Ingestion has always been content-addressed (`documents/<sha256>`) — the right
identity, and unreadable. Documents ingested before the `filename` column existed
have no name in the database, but the bytes on disk still do, and the hash is the
bridge.

It does not guess. A document whose bytes are not in the directory keeps no name,
and the console then says `naamloos (<first 8 of the hash>)` rather than printing
a hash where a name belongs. A name already recorded is kept — that one came from
the caller at ingest time, which beats a file that happens to sit in a directory
today; `--overwrite` says otherwise.

Reports four numbers: named, kept, documents without a file, files without a
document.

## `wordsworth-measure-combinations`

Counts, per declared combination, in how many documents **every** type occurs.
Measure before claiming: without this number, any statement about quasi-
identifiers in a corpus is a guess.

```bash
wordsworth-measure-combinations profiles/example-wi.json
```

It accepts a profile (it reads the `combinations` block) or a bare JSON list of
`{types, reason}` declarations. Output is one line per combination:

```
    12  BSN + POSTCODE
     0  DATE + GENDER + POSTCODE  [unobservable: DATE, GENDER]
```

Two things to read carefully.

The count comes from the pseudonyms the pipeline **minted** per document
(`document_pseudonyms`), not from re-running the detectors over the source text.
That makes it a statement about what the pipeline did, on the text it saw.

`unobservable` names types the corpus carries nowhere, because the pipeline has
no detector for them. "Does not occur" and "cannot be seen" are different
answers, and a bare zero gives the reassuring one.

Exit code 2 if the file declares no combinations.

## `wordsworth-sealed-orphans`

Lists sealed objects under `documents/` that open under no key row — there is
no row for their key, or the row names another key id — and are older than
one hour. See [the how-to](../how-to/sealed-orphans.md) for why these appear
and when it is safe to remove them.

```bash
wordsworth-sealed-orphans            # dry run: what it would remove
wordsworth-sealed-orphans --apply    # actually remove them
```

`--apply` removes exactly the objects the dry run listed. A sealed object with
its own key row, a legacy plaintext object, and any object younger than one
hour (a write still in flight) are never touched.

## Examples

```bash
# one-off, explicit URL
wordsworth --url https://wordsworth-api.tail8f7877.ts.net health

# ingest a corpus directory in small batches
wordsworth --url https://wordsworth-api.tail8f7877.ts.net ingest /data/corpus --batch 5

# search and inspect
wordsworth search "vergunning" --dossier zaak-a --size 5
wordsworth state 66c86e91-830f-4ed7-99cf-ac4407d262fb

# how often does a declared combination actually occur?
wordsworth-measure-combinations profiles/example-wi.json
```

See also the live, interactive API docs at `/docs` (Swagger) and `/redoc` on a
running instance.
