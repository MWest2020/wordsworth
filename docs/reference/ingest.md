---
status: draft
last_reviewed: 2026-10-23
---

# `POST /ingest`

Uploads one or more PDFs (`multipart/form-data`, field `files`) and drives
each through the full straat: ingest → OCR recovery (if scanned) → anonymize →
store → index. See `/docs` (Swagger) for the live schema; this page is the
parameters and what they cause to be recorded.

## Parameters

| name | required | what |
| --- | --- | --- |
| `files` | yes | one or more PDFs |
| `dossier` | yes | the dossier these documents belong to; a document in none is invisible to every scoped search |
| `domain` | no | pseudonymisation domain for the batch; default `WORDSWORTH_DEFAULT_DOMAIN` |
| `source_url` | no | where the bytes were fetched from. `https://` with a host, at most 2048 characters. A malformed value is refused: `400` with the reason, nothing ingested |
| `fetched_at` | no | when the bytes were fetched, ISO-8601 with a timezone (e.g. `2026-10-20T09:30:00+00:00`). A malformed value is refused the same way |

`source_url` and `fetched_at` apply to every file in one request — one upload
is one delivery from one place. Neither is required: an unpublished document
has no URL, and omitting both leaves ingest exactly as it was before these
parameters existed.

## What is recorded

For every ingested document, wordsworth computes `source_sha256` itself — the
sha256 of the uploaded bytes, the same digest the content-addressed object key
already carries. **It is never taken from the request**: a client-supplied
hash would only repeat what the client claims, and would prove nothing.

`source_url`, `fetched_at` (when given) and `source_sha256` (always) are
written to:

- the `documents` row (`source_url`, `fetched_at`, `source_sha256` columns,
  all nullable), and
- the `register` step of that document's append-only audit record — so the
  hash-chained trail proves them too, not only the current row.

`GET /documents/{id}` returns all three top-level (`source_url`, `fetched_at`,
`source_sha256`), and the full `register` payload under `steps`.

## The key service is unreachable: the batch stops

Sealing an original needs the key service (OpenBao Transit): minting a data
key for a new object, or unwrapping one to read an original back. A refusal
there says something about the service, not about the file in hand, so the
batch stops at the first one instead of reporting every later file as its own
failure.

The response is `503`:

```json
{"detail": "key service unavailable",
 "total": <files in the request>,
 "indexed": <count of "indexed" among results>,
 "results": [<the IngestResult of every file completed before the failing one>]}
```

`detail` is always the fixed string above — existing clients that only read
`detail` keep working. `results` has the same per-file shape as the `200`
response, one entry per file that finished before the batch stopped.

Which files are stored:

- every file reported in `results` is stored exactly as it would be in a
  `200` response (sealed, indexed or otherwise terminal);
- the file that hit the key refusal, and every file after it in the same
  request, are **not** stored — *unless* the refusal came from `process`'s
  read-back of an original that this same request just wrote: that write
  already committed, and it is not rolled back (there is no compensating
  delete on the read path; `wordsworth-sealed-orphans` sweeps a sealed object
  that ends up with no usable row).

This is the one exception to "a failing file does not abort the batch": every
other per-file error (parse, empty upload, unsupported format, a downstream
outage) still continues the batch, exactly as before.

`wordsworth-ingest` and its `--manifest` form (below) fail the same way: they
exit non-zero, print `key service unavailable` on stderr, and do not go on to
the next file.

In maintenance mode `POST /ingest` and `POST /reprocess` answer 503 with
`Retry-After: 60` before the upload is read; `wordsworth-ingest` (also
`--manifest`) exits 75 instead
([maintenance mode](architecture.md#maintenance-mode)).

## Ingest racing a deletion

Content already ingested is the live document for its bytes. Before writing
the original, ingest locks that document's row `FOR SHARE` and checks again
that it is still live (#452). A deletion locks the same row before it removes
anything, so it either commits first or waits for the ingest to commit. When the deletion won, the bytes are
ingested as a new document, exactly as if they arrived after it (see
document-deletion, "The same bytes can be ingested again"); the deleted
document gets no write and no key row. OCR recovery retiring a scan locks
the scan's row the same way, so an ingest of the scan's bytes waits for it and
then becomes a new document too.

Processing (`process`: profile, extract, anonymize, index) locks the row
`FOR SHARE` too, before it reads the document's state (#462). A deletion that
arrives while a document is processed waits until processing commits, and
then removes what it wrote: the index entry and the stored text. A deletion
already under way makes processing wait; it then reads `deleted` and does
nothing. Re-anonymizing (`reanonymize`, the `reprocess` backfill) takes the
same lock the same way (#463), so a deletion cannot be undone by a backfill
that read the document just before it. A dossier deletion locks all its members' rows, and the rows of
their superseded copies, before its first audit record, so it does not
deadlock with either, nor with a deletion of such a copy.

A deleted document that still holds its content key (deleted before deletions
released it) is refused. `POST /ingest` reports that file with
`"state": "error"` and the fixed `error` "no live document for these bytes
could be locked; a deleted document still holding their object key is
released by wordsworth-release-deleted-keys"; the rest of the batch goes on.
`wordsworth-ingest` prints `<file>: refused: …` on stderr, goes on, and the
run exits with status 1. The server log has one `ingest_refused` JSON line with
the document id and the object key; run `wordsworth-release-deleted-keys
--apply` and ingest again.

## A page with no text layer

A document whose text extraction and OCR recovery together yield no text ends
in a visible error state (`unprocessable_ocr`, shown by the API and the
console) and is never indexed — never an empty text pushed into the search
index. See the `document-lifecycle` spec for the state machine.

## `wordsworth-ingest --manifest` — manifest-driven corpus ingest

`wordsworth-ingest` (`src/wordsworth/ingest_corpus.py`) accepts an optional
`--manifest <file>` alongside `--corpus-dir` and `--dossier`. Without it,
ingest behaves exactly as before. With it, the stricter rules below apply —
one entry point for both a scripted fetch and a person fetching by hand, so a
pilot-only script never drifts from the one ingest path.

### Manifest format

One JSONL record per file, the same format every fetcher writes
(`wordsworth.manifest.manifest_line`/`read_manifest`):

| field | what |
| --- | --- |
| `file` | the file name, as it sits in `--corpus-dir` |
| `url` | where the bytes were fetched from |
| `fetched_at` | when they were fetched, ISO-8601 with a timezone |
| `sha256` | the fetcher's own digest of the bytes |
| `bytes` | their size |
| `status` | the fetch's HTTP status |
| `ok` | whether the fetch succeeded |

Before anything is ingested:

- a `*.pdf` in `--corpus-dir` with no manifest entry **aborts the whole run**,
  naming the file;
- every file's sha256 is **recomputed from the bytes on disk** and checked
  against its manifest entry — the manifest's sha256 is never trusted over the
  bytes — and a mismatch aborts the whole run, naming the file and both
  digests;
- `check.json` (below) must pass.

Each document is then ingested with the entry's `url` as `source_url` and the
entry's `fetched_at` as `fetched_at`. **`fetched_at` always comes from the
manifest** — it is never replaced by the time ingest itself ran; that would
make an incomplete provenance record look complete.

### Read-back: the proof, not a re-run

After each document is ingested (and committed), the script reads back that
document's `register` audit record and compares `source_url` and `fetched_at`
with the manifest entry. A difference, or either field missing, fails that
document with the reason, and the run's exit status is non-zero.

This is the check that catches the pitfall `ingest()` doesn't close on its
own: the object key is `documents/<sha256 of the bytes>`, and a byte-identical
file already ingested (in this dossier or in another one) makes
`register_live()` return the **existing** document — silently keeping its old
(possibly empty) provenance rather than recording the new delivery. A
duplicate delivery therefore **keeps its first recorded provenance and fails
the manifest run**; it does not overwrite it. (Recording provenance on
re-delivery would change what a document's provenance means once it exists —
that needs its own change, and is out of scope here.)

### Homelab only

A manifest run requires the environment variable `WORDSWORTH_BACKEND_ENV` to
be exactly `homelab`. Missing, empty, `alma`, or any other value refuses the
run before any file is touched. The backend is never inferred from a backend
URL or host (both clusters resolve under `*.svc.cluster.local`, so a host
allow-list or DNS resolution cannot tell them apart) and is never defaulted —
a default would be a silent fallback.

### A layer that did not run fails the run

In a manifest run, a document that does not reach `indexed` because some
layer did not run — OpenAnonymiser being unreachable included — is reported
as failed, never as a success with a note, and the run's exit status is
non-zero.

### `check.json` — the pilot's completed check

A manifest run refuses to start unless `check.json`, a JSON object **in the
same directory as `manifest.jsonl`**, passes. Required fields:

`checked_by`, `checked_at` (ISO-8601 with a timezone), `robots_txt_url`,
`robots_txt` (verbatim), `paths_used`, `paths_disallowed_used`, `terms`,
`anubis`, `user_agent`, `delay_seconds`, `decision`.

The gate passes only when every field above is present, `paths_disallowed_used`
is empty, and `decision` is `"proceed"`. Otherwise the manifest is refused and
the refusal names the failed condition:

- `check.json` missing next to the manifest;
- a required field missing;
- `paths_disallowed_used` not empty (a disallowed path was fetched);
- `decision` is not `"proceed"` (e.g. `"stop"`).

There is no flag or config path for `check.json` — it always sits next to the
manifest it gates, so there is nothing to mis-point. See
`docs/reference/evaluation.md` ("The published-dossier pilot") for the gate
order (check, then manifest, then ingest) in context.
