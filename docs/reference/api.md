---
status: current
last_reviewed: 2027-01-01
---

# API reference

Every route of the Wordsworth API, grouped by task, with who may call it and an
example. The examples were run against the [local demo](../how-to/local-demo.md)
on 1 January 2027: synthetic letters, made-up names, BSNs that pass the
eleven-test and belong to nobody. Ids are shortened where they would only add
noise. The live schema of a running installation is at `/docs` (Swagger),
`/redoc` and `/openapi.json`.

The key service has its own API, reached only by Wordsworth itself:
[key-service API](key-service-api.md).

## Authentication and rights

API-key authentication is off unless `WORDSWORTH_API_KEYS` is set
([api-auth](../how-to/api-auth.md)); production runs with it on. A caller then
sends `X-API-Key: <key>` on every request except `/health` and `/metrics`.
A person can also log in through an identity provider
([access identity](../how-to/access-identity.md)).

The **Auth** column below uses these levels:

| Level | Who passes |
|---|---|
| open | anyone, also without a key |
| key | any valid key |
| reader | a key whose label is on `WORDSWORTH_CORPUS_READ_LABELS` (with the list empty: any key) |
| issuer | a key whose label is on `WORDSWORTH_GRANT_ISSUER_LABELS` |
| grant | any valid key; then decided by the grant in the body: the caller must be its recipient |
| issuer or admin | an issuer label, or a person with the `beheerder` (admin) role |

The refusals:

```json
401  {"detail": "invalid or missing API key"}
403  {"detail": "caller not authorized for corpus read"}
503  {"detail": "..."}            # maintenance mode on a paused write, Retry-After: 60
```

On the three uploads the 403 comes before the maintenance 503; on the other
paused writes (roles, grants, deletes) the 503 comes first
([maintenance mode](architecture.md#maintenance-mode)). A refused caller's
request body is not read, so a malformed body from a refused caller gets a
403, not a 422. The exceptions are the two reveal routes and the console
login, where the body (the grant, the key) is what decides.

Routes are mounted only when the backend they need is configured: uploads and
deletes need object storage and the search index, `/hybrid` needs embeddings,
`/ask` and summaries need a language model. A production installation has all
of them.

Some routes exist only in some configurations. *Reversible* means the
installation runs with `WORDSWORTH_REVERSIBLE=true` (pseudonymisation with
keys); see [how Wordsworth works](../explanation/how-wordsworth-works.md#4-replacement-anonymise-or-pseudonymise).

## Overview

| Task | Method and path | Auth | Only when |
|---|---|---|---|
| Operations | `GET /health` | open | |
| | `GET /metrics` | open | a database |
| Put documents in | `POST /ingest` | reader | |
| | `POST /reprocess` | reader | reversible |
| Read a document | `GET /documents/{id}` | reader | |
| | `GET /documents/{id}/state` | reader | |
| | `GET /documents/{id}/anonymized` | reader | |
| | `GET /documents/{id}/redacted.pdf` | reader, or a grant on that document | object store |
| | `GET /export/anonymized.zip` | reader | |
| Search and rank | `GET /search` | reader | |
| | `GET /hybrid` | reader | embeddings configured |
| | `GET /ask` | reader | a generator configured |
| | `GET /export/ranking.csv` | reader | |
| Topics and summaries | `POST /dossiers/{id}/topics` | reader | |
| | `GET /dossiers/{id}/topics` | reader | |
| | `PATCH /topics/{id}` | reader | |
| | `POST /topics/{id}/label` | reader | |
| | `POST /dossiers/{id}/summaries` | reader | a generator configured |
| Pseudonymise and reveal | `POST /grants` | issuer | a grant store |
| | `GET /grants/{id}` | reader or issuer | a grant store |
| | `POST /grants/{id}/revoke` | issuer | a grant store |
| | `POST /documents/{id}/reveal` | grant | reversible |
| | `POST /documents/{id}/reveal.pdf` | grant | reversible, object store |
| Datasets | `POST /datasets/pseudonymize` | issuer | reversible |
| Rights | `GET /roles`, `POST /roles` | issuer | |
| | `PUT /roles/{name}/types` | issuer | |
| | `POST /roles/{name}/deactivate`, `/activate` | issuer | |
| | `GET /group-roles` | issuer | |
| | `PUT /group-roles/{group}/{role}`, `DELETE` | issuer | |
| Detection feedback | `POST /documents/{id}/feedback` | reader | |
| Delete | `DELETE /documents/{id}` | issuer or admin | |
| | `DELETE /dossiers/{id}` | issuer or admin | |

The console (`/console/...`) is HTML for people, behind the same checks; it is
described in [the console](../how-to/console.md) and not listed here.

## Operations

### `GET /health`

```sh
curl -s $API/health
```
```json
{"status": "ok"}
```

### `GET /metrics`

Prometheus text: `wordsworth_documents_total` per state,
`wordsworth_transitions_total` per step, `wordsworth_failed_total`. No
document data.

## Put documents in

### `POST /ingest`

Upload one or more PDFs (`multipart/form-data`, field `files`) and run each
through the whole pipeline. Query parameters: `dossier` (required), `domain`,
`source_url`, `fetched_at`. Details: [ingest reference](ingest.md).

```sh
curl -s -H "X-API-Key: $K" -F files=@besluit-parkeren.pdf \
  "$API/ingest?dossier=Demo-dossier%20(synthetisch)"
```
```json
{
  "total": 1,
  "indexed": 1,
  "results": [
    {"filename": "besluit-parkeren.pdf",
     "document_id": "f429c549-8e17-4769-b031-5ef09382829f",
     "state": "indexed", "duration_ms": 1840.2,
     "counts": {"bsn": 1, "iban": 0, "email": 1, "person": 1,
                "location": 1, "postcode": 1},
     "error": null}
  ]
}
```

A file that fails does not stop the batch. A file that cannot be read as a
PDF ends in `state: "failed"` (the reason is in its audit trail). A downstream
outage, such as the model service not answering, gives `state: "retryable"`
with the error class in `error`: the document and its sealed original are
registered, but nothing is anonymised or indexed until it is processed again.
Any other error gives `state: "error"` with its class. `400` without a dossier, or with a
malformed `source_url` or `fetched_at`. `503 key service unavailable` stops the
batch and returns the results so far.

### `POST /reprocess`

Run the reversible de-identification again over stored documents, for example
after a change to the detection lists. Body (optional): `document_ids` (all
indexed documents by default) and `only_outdated` (only documents processed
under older lists). Long-running.

```json
{"only_outdated": true}
```
```json
{"total": 28, "reanonymized": 3, "skipped": 25, "retryable": 0, "failed": 0,
 "problems": {},
 "entity_counts": {"f429c549-…": {"PERSON": {"before": 1, "after": 2, "added": 1, "removed": 0}}}}
```

## Read a document

### `GET /documents/{id}`

State, timing, counts per type and per layer, provenance and the audit trail
(`steps`). Never a value.

```sh
curl -s -H "X-API-Key: $K" $API/documents/f429c549-8e17-4769-b031-5ef09382829f
```
```json
{
  "document_id": "f429c549-8e17-4769-b031-5ef09382829f",
  "domain": "_global",
  "source_url": null,
  "fetched_at": null,
  "source_sha256": "3aa25a39…af392",
  "state": "indexed",
  "duration_ms": 44.6,
  "counts": {"bsn": 1, "iban": 0, "email": 1, "person": 1, "location": 1, "postcode": 1},
  "pii_counts_by_category": {"c1": 5, "c2": 0, "c3": 0},
  "detections": {
    "deterministic": {"BSN": {"count": 1, "max_score": 1.0, "min_score": 1.0, "below_threshold": 0}}
  },
  "pages": 1,
  "steps": [
    {"step": "register", "from_state": null, "to_state": "registered",
     "ts": "2027-01-01T19:46:07.855472+00:00",
     "payload": {"domain": "_global", "source_sha256": "3aa25a39…af392"}}
  ]
}
```

`404 unknown document`. A deleted document still answers `200`, with state
`deleted` and its trail.

### `GET /documents/{id}/state`

```json
{"document_id": "f429c549-8e17-4769-b031-5ef09382829f", "state": "indexed"}
```

A retired duplicate also carries `superseded_by`.

### `GET /documents/{id}/anonymized`

The stored text, with codes in place of values. `view=tokens` (default) or
`view=legible` (numbered placeholders and a legend).

```sh
curl -s -H "X-API-Key: $K" "$API/documents/f429c549-…/anonymized?view=legible"
```
```json
{
  "document_id": "f429c549-8e17-4769-b031-5ef09382829f",
  "anonymized_text": "…Dit besluit betreft [PERSOON 1], burgerservicenummer [BSN 1].\r\nCorrespondentie verloopt via [EMAIL 1].\r\nBetrokkene woont aan de [LOCATIE 1], postcode [POSTCODE 1] Wijchen.…",
  "view": "legible",
  "legend": {
    "[PERSOON 1]": "[PERSON:fc796423]",
    "[BSN 1]": "[BSN:ba6f7e7a]",
    "[EMAIL 1]": "[EMAIL:429cb358]",
    "[LOCATIE 1]": "[LOCATION:86aa46a7]",
    "[POSTCODE 1]": "[POSTCODE:50461ff3]"
  }
}
```

With the default view, `anonymized_text` holds the codes themselves
(`[PERSON:fc796423]`) and `legend` is `null`. `409` if the document is not
de-identified yet.

### `GET /documents/{id}/redacted.pdf`

The anonymised PDF (`application/pdf`). The path keeps its old name; it is an
API contract. Answers `409` with `no box map yet`, `stale` or `document is
superseded by …`, see [the anonymised PDF](../how-to/pdf-redaction.md).

```sh
curl -s -H "X-API-Key: $K" -o anonymised.pdf $API/documents/f429c549-…/redacted.pdf
```

### `GET /export/anonymized.zip`

A ZIP with one `<document_id>.txt` of stored text per indexed document, over
every dossier (there is no `dossier` parameter). Optional `document_ids`
(comma-separated) to pick documents, and `view`.

```
  Length  Name
     545  07b884ef-d6d8-4906-89f4-437622d08593.txt
     543  0cb90f15-c603-4f6e-93f4-0c6508f31290.txt
```

## Search and rank

`/search`, `/hybrid` and `/ask` take a required scope: `dossier=<name>` or
`dossier=alle`. Without it: `400 name a dossier, or 'alle' for every dossier`.
`/export/ranking.csv` has no scope parameter yet and ranks over every dossier.

### `GET /search`

BM25. Parameters: `q`, `size` (default 10), `dossier`, `topic`.

```sh
curl -s -H "X-API-Key: $K" "$API/search?q=parkeervergunning&size=2&dossier=alle"
```
```json
{
  "query": "parkeervergunning",
  "dossier": "alle",
  "topic": null,
  "hits": [
    {"document_id": "fd7df59f-…", "score": 2.0, "object_key": "documents/b84384c9…"},
    {"document_id": "f429c549-…", "score": 2.0, "object_key": "documents/3aa25a39…"}
  ]
}
```

### `GET /hybrid`

BM25 and vector search fused with Reciprocal Rank Fusion. Same parameters and
shape as `/search`. **The order of `hits` is the ranking**; `score` is a
component score and is not sorted (in the example the second hit has the
higher number).

```json
{"query": "parkeervergunning", "dossier": "alle", "topic": null,
 "hits": [
   {"document_id": "fd7df59f-…", "score": 0.326599, "object_key": "documents/b84384c9…"},
   {"document_id": "dddf1224-…", "score": 0.35218,  "object_key": "documents/c1aa057f…"}
 ]}
```

### `GET /ask`

A question answered by the local language model from the documents search
finds in the dossier (whole texts, or their best passages where
`WORDSWORTH_ASK_SOURCES=passages`). Parameters: `q`, `k` (default 5), `dossier`. `budget` says how much of
the model's window was used and whether a source was dropped or cut.

```sh
curl -s -H "X-API-Key: $K" "$API/ask?q=Wie%20controleert%20de%20parkeervergunning%3F&k=2&dossier=alle"
```
```json
{
  "query": "Wie controleert de parkeervergunning?",
  "answer": "…",
  "citations": ["dd63d866-…", "4030681f-…"],
  "budget": {"num_ctx": 4096, "estimated_prompt_tokens": 734,
             "sources_sent": 2, "sources_dropped": [], "source_cut": null}
}
```

The demo's generator only echoes the question; a real installation answers
from the passages.

### `GET /export/ranking.csv`

The BM25 ranking for one query as CSV, over every dossier (there is no
`dossier` parameter yet). Parameters: `query`, `k` (default 50).

```csv
rank,document_id,score,object_key
1,fd7df59f-8879-40d2-a02a-6d33d1148e97,2.0,documents/b84384c9…
2,f429c549-8e17-4769-b031-5ef09382829f,2.0,documents/3aa25a39…
3,caa5dcc9-e37b-4b51-a233-fa7edd32dc74,2.0,documents/ddf5fa49…
```

## Topics and summaries

### `POST /dossiers/{id}/topics` and `GET /dossiers/{id}/topics`

`POST` clusters the dossier's documents and names each group from its
distinguishing terms; `GET` returns the last result.

```json
{"dossier_id": "3f66a65b-…",
 "topics": [
   {"id": "662265fb-…", "dossier_id": "3f66a65b-…",
    "name": "accommodatie · besteding · jeugdactiviteiten",
    "computed_name": "accommodatie · besteding · jeugdactiviteiten",
    "given_name": null, "computed_at": "2027-01-01T19:54:41.646655Z",
    "document_count": 5,
    "llm_label": null, "llm_description": null, "llm_model": null, "llm_at": null}
 ]}
```

### `PATCH /topics/{id}`

Give a topic a name a person recognises. Body `{"name": "Jeugd en sport"}`;
the response is the topic with `given_name` set and `computed_name` kept.

### `POST /topics/{id}/label`

Ask the local language model for a label and a one-line description.
Response: `topic_id`, `labelled`, `reason` (why not, if not), `label`,
`description`, `model`, `at`.

### `POST /dossiers/{id}/summaries`

Write the missing summaries of a dossier's documents with the local model
(`extractief=true` for an extractive summary without a model). Response:
`dossier_id`, `model`, `seen`, `made`, `skipped`, `failed`, `without_text`.
See [summaries](../how-to/samenvattingen.md).

## Pseudonymise and reveal

Pseudonymisation itself happens at ingest in reversible mode. These routes
decide who may see a value again. Walkthrough:
[pseudonymise and reveal](../how-to/pseudonymise-and-reveal.md); all rules:
[grants](../how-to/grants.md).

### `POST /grants`

Body: `recipient` (required), `allowed_types`, `document_id`, `expires_at`
(ISO-8601 with a timezone), `ppl`, `role`, `domain`. A grant without a
`document_id` is refused unless the installation allows global grants.

```sh
curl -s -H "X-API-Key: $K" -H 'content-type: application/json' $API/grants -d '{
  "recipient": "mark", "allowed_types": ["PERSON"],
  "document_id": "f429c549-8e17-4769-b031-5ef09382829f",
  "expires_at": "2027-01-31T00:00:00+00:00"}'
```
```json
201
{"grant_id": "24a3579eee284e2882bf2861878d2b3c", "recipient": "mark",
 "allowed_types": ["PERSON"], "ppl": null,
 "document_id": "f429c549-8e17-4769-b031-5ef09382829f", "domain": "_global",
 "status": "active", "created_at": "2027-01-01T19:52:15.598758+00:00",
 "revoked_at": null, "expires_at": "2027-01-31T00:00:00+00:00"}
```

### `GET /grants/{id}` and `POST /grants/{id}/revoke`

Both return the grant as above; after a revoke, `status` is `revoked` and
`revoked_at` is set. Revoking twice is fine.

### `POST /documents/{id}/reveal`

Body: `grant_id` (required) and `types` (optional; by default everything the
grant allows). Only the caller named as the grant's recipient gets an answer;
every other refusal is the same `403`.

```sh
curl -s -H "X-API-Key: $K" -H 'content-type: application/json' \
  $API/documents/f429c549-…/reveal -d '{"grant_id": "3963eef4…", "types": ["PERSON"]}'
```
```json
{
  "document_id": "f429c549-8e17-4769-b031-5ef09382829f",
  "revealed_text": "…Dit besluit betreft Bart van Dijk, burgerservicenummer [BSN:ba6f7e7a].…",
  "revealed_types": ["PERSON"],
  "authorized_types": ["PERSON"],
  "resolved_types": ["PERSON"],
  "withheld_types": [],
  "grant_id": "3963eef45c7f48aa86fc8d610d4d07e5",
  "by_legal_basis": {"Art. 6": {"revealed": ["PERSON"], "withheld": []}}
}
```

(The name is one of the demo's made-up names.) Every reveal writes a
`deanonymize` audit record with the caller, the grant and the codes, never the
value.

### `POST /documents/{id}/reveal.pdf`

The same body and checks; returns the anonymised PDF with the granted types
shown from the original page. Never cached, audited like `/reveal`.

## Datasets

### `POST /datasets/pseudonymize`

Multipart: `file` (CSV with a header row) and exactly one of `profile` (inline
JSON) or `profile_name`. Pseudonymises the columns the profile names with the
corpus's keys. Response: `csv` (the pseudonymised file), `rows`, `columns`,
`unique_pseudonyms`, `rows_without_record_key`, `domain`, `mode`, `format`,
`profile_sha256`, `warnings` (unselected columns that look like personal
data), `combinations`, `dataset_id`, `audit_seq`. See
[dataset pseudonymisation](../how-to/dataset-pseudonymisation.md).

## Rights

Roles say which types a person may have revealed; groups from the identity
provider map to roles. See [roles](../how-to/roles.md).

```sh
curl -s -H "X-API-Key: $K" -H 'content-type: application/json' $API/roles \
  -d '{"name": "woo-behandelaar", "allowed_types": ["PERSON", "EMAIL"]}'
```
```json
{"name": "woo-behandelaar", "allowed_types": ["EMAIL", "PERSON"], "active": true,
 "created_at": "2027-01-01T19:54:40.343616Z", "created_by": "mark"}
```

| Route | Body | Response |
|---|---|---|
| `GET /roles` | | list of roles as above |
| `PUT /roles/{name}/types` | `{"allowed_types": ["PERSON"]}` | the role |
| `POST /roles/{name}/deactivate` | `{"reason": "…"}` (breakglass) | the role, `active: false` |
| `POST /roles/{name}/activate` | `{"reason": "…"}` | the role, `active: true` |
| `GET /group-roles` | | `[{"group": "team-woo", "role": "woo-behandelaar", "created_by": "mark", "created_at": "…"}]` |
| `PUT /group-roles/{group}/{role}` | | the mapping |
| `DELETE /group-roles/{group}/{role}` | | `204`, also when there was nothing to remove |

## Detection feedback

### `POST /documents/{id}/feedback`

Report a false positive (`fp`) or a false negative (`fn`) by type and code,
never by value. It is recorded in the audit trail; the detection lists change
only through a reviewed change in git ([detection lists](../how-to/detection-lists.md)).

```json
{"kind": "fp", "type": "LOCATION", "token": "[LOCATION:86aa46a7]"}
```
```json
201
{"document_id": "f429c549-…", "seq": 190,
 "recorded": {"kind": "fp", "type": "LOCATION", "token": "[LOCATION:86aa46a7]", "caller": "mark"}}
```

## Delete

### `DELETE /documents/{id}`

Irreversible. Removes the content and keeps the row and its audit trail; the
response counts what went ([deleting documents](../how-to/deleting-documents.md)).

```json
{"document_id": "fd7df59f-8879-40d2-a02a-6d33d1148e97", "object": 1,
 "original_scan": 0, "text": 1, "renders_removed": 0, "box_maps_removed": 1,
 "summaries_removed": 0, "pseudonyms": 3, "mappings": 3, "index_entries": 1,
 "grants": 0, "keys_destroyed": 0}
```

After it, `/anonymized`, `/redacted.pdf` and `/feedback` answer
`410 {"detail": "document deleted"}`; `GET /documents/{id}` and `/state` answer
`200` with state `deleted`.

### `DELETE /dossiers/{id}`

Deletes the dossier, its topics and its memberships. A member document is
deleted as above only if it belongs to no other dossier; otherwise it only
loses this membership.

## Not in the API yet

- Key export and import: planned, see [export keys](../how-to/export-keys.md).
- Search on a real value ("every document about this person") through the key
  service: proposed, `openspec/changes/search-by-value`.
- Verifying the audit chain or exporting it over HTTP: library functions only.
- Choosing anonymise or pseudonymise per request: the mode is per
  installation. See [roadmap: backbone and UI](../explanation/roadmap-backbone-and-ui.md).
- Versioned paths (`/v1/...`): the API is not versioned yet; the same plan
  covers it.
