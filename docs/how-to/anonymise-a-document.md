---
status: current
last_reviewed: 2027-01-01
---

# Anonymise a document

Upload a PDF, wait for it to be indexed, and take the anonymised text or PDF.
Every route is in the [API reference](../reference/api.md); what happens inside
is in [how Wordsworth works](../explanation/how-wordsworth-works.md).

## Before you start

- A running Wordsworth with the model service (OpenAnonymiser) reachable. The
  [local demo](local-demo.md) refuses uploads on purpose, because its stand-in
  detector only knows the values it seeded; use it to look at the result
  pages, not to anonymise your own file.
- An API key whose label is on the read list (`WORDSWORTH_CORPUS_READ_LABELS`),
  in `$K`, and the API's address in `$API`.
- **Which mode the installation runs in.** With `WORDSWORTH_REVERSIBLE=true`
  each value becomes a code such as `[PERSON:fc796423]` and its encrypted value
  is kept, so a person with a grant can see it later; only this mode produces an
  anonymised PDF. With the default (`false`) the replacement is irreversible:
  no value is kept anywhere and there is no PDF, only text. The mode applies to
  the whole installation; you cannot choose it per upload yet.

## 1. Upload

```sh
curl -s -H "X-API-Key: $K" -F files=@besluit.pdf \
  "$API/ingest?dossier=Mijn%20dossier"
```

Or a whole directory with the command-line client:

```sh
export WORDSWORTH_API_KEY=$K
wordsworth --url $API ingest ./stukken --dossier "Mijn dossier"
```

Only PDFs are accepted. A scan without a text layer is recovered with local
OCR first. Each file is reported on its own: look for `"state": "indexed"` and
keep the `document_id`.

| State | Meaning |
|---|---|
| `indexed` | done |
| `failed` | the file could not be read as a PDF; the reason is in the document's audit trail |
| `retryable` | a service downstream did not answer, most often the model service; `error` names the class. The document is registered, but nothing was anonymised or indexed. Upload the same file again or run `POST /reprocess` when the service is back |
| `error` | any other error; `error` names the class |

A document is never indexed half anonymised: without the model, nothing of it
reaches the index.

## 2. Read the anonymised text

```sh
curl -s -H "X-API-Key: $K" "$API/documents/<document_id>/anonymized?view=legible"
```

`view=legible` shows numbered placeholders (`[PERSOON 1]`, `[BSN 1]`) and a
legend from placeholder to code. Without it you get the codes themselves.

Several documents at once, as text files in a ZIP (leave out `document_ids`
for every indexed document in every dossier; there is no dossier filter yet):

```sh
curl -s -H "X-API-Key: $K" -o anoniem.zip \
  "$API/export/anonymized.zip?view=legible&document_ids=<id1>,<id2>"
```

## 3. Take the anonymised PDF

```sh
curl -s -H "X-API-Key: $K" -o anoniem.pdf "$API/documents/<document_id>/redacted.pdf"
```

Each page is rebuilt from an image, with a black box and a label over every
detected value; the text that was not replaced stays searchable.

If you get `409` instead:

| Detail | Meaning | What to do |
|---|---|---|
| `no box map yet …` | irreversible mode, or a value could not be located on the page, so no PDF was made rather than one with a value left visible | see [the anonymised PDF](pdf-redaction.md#the-value-not-located-audit-record) |
| `stale` | the detection lists changed since this document was processed | process it again: `POST /reprocess` with `{"document_ids": ["<id>"]}` |
| `document is superseded by …` | this is a retired copy (a scan replaced by its OCR-recovered version, or a duplicate retired by `wordsworth-dedupe`); uploading the same bytes again reuses the live document instead | fetch the id in the message |

## 4. Check what was found

```sh
curl -s -H "X-API-Key: $K" "$API/documents/<document_id>"
```

`counts` gives the number of replaced values per type, `detections` the same
per layer (rules, lists, model) with the model's scores, and `steps` the audit
trail of this document. None of it contains a value.

## 5. Report a mistake

A word that was replaced but is not personal data (a false positive), or a
value that was missed (a false negative):

```sh
curl -s -H "X-API-Key: $K" -H 'content-type: application/json' \
  "$API/documents/<document_id>/feedback" \
  -d '{"kind": "fp", "type": "LOCATION", "token": "[LOCATION:86aa46a7]"}'
```

Feedback is recorded by type and code, never by value. It does not change the
document by itself: the detection lists in `lists/` change through a reviewed
change in git, after which `POST /reprocess` with `{"only_outdated": true}`
processes every document again under the new lists
([detection lists](detection-lists.md)).

## What this does not promise

Detection is measured on a small set of published documents, not on
unpublished ones; see [limits and evaluation](../explanation/limits-and-evaluation.md)
before you rely on it for documents that were never anonymised by a person.
