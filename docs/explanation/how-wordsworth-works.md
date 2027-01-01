---
status: current
last_reviewed: 2027-01-01
---

# How Wordsworth works

From an uploaded file to a search result, a revealed value and an anonymised
PDF: each step, what it stores, and what it refuses to do. File references are
relative to the repository root. The measured quality of each step is in
[limits and evaluation](limits-and-evaluation.md).

## The pipeline at a glance

```mermaid
flowchart LR
    U[Upload<br/>POST /ingest] --> R[register<br/>sha256, dossier, domain]
    R --> P{text layer?}
    P -- yes --> X[extract text<br/>pdfium]
    P -- no --> O[OCR recovery<br/>ocrmypdf, local] --> X
    X --> D[detect personal data<br/>rules, model, lists]
    D --> T[replace every value<br/>with a code]
    T --> S[(stored text<br/>codes only)]
    T --> I[(search index<br/>BM25 + bge-m3 vectors<br/>codes only)]
    T --> B[(box map<br/>where each value sits<br/>on the page)]
    T --> M[(encrypted values<br/>+ wrapped keys)]
    R --> E[(original, sealed<br/>own key per object)]

    I --> Q[search · hybrid · ask]
    S --> A[anonymised text]
    B --> PDF[anonymised PDF]
    M --> RV[reveal one type<br/>with a grant]

    subgraph audit [append-only, hash-chained audit trail]
      direction LR
      a1[every state change] --- a2[every reveal] --- a3[every deletion]
    end
```

Every arrow that changes a document's state writes an audit record in the same
transaction. The state a document is in (`registered`, `extractable`,
`unprocessable_ocr`, `extracted`, `anonymized`, `indexed`, `failed`,
`superseded`, `deleted`) is derived from its latest record, never stored as a
column of its own (`src/wordsworth/states.py`, `src/wordsworth/audit.py`).

## 1. Ingest: what goes in today

- **PDF only, for documents.** `POST /ingest` takes one or more files in a
  multipart upload, with a required `dossier` and an optional pseudonymisation
  `domain`, `source_url` and `fetched_at`
  ([ingest reference](../reference/ingest.md)). A file that pdfium cannot open
  as a PDF ends in `failed`, with only the error class reported.
- **Born-digital PDFs** go straight to text extraction.
- **Scanned PDFs** (no text layer) rest in `unprocessable_ocr` until the OCR
  recovery step adds a text layer with `ocrmypdf` (Tesseract, local) and sends
  the new PDF through the ordinary path (`src/wordsworth/ocr.py`,
  `src/wordsworth/recovery.py`).
- **CSV datasets** have their own route, `POST /datasets/pseudonymize`: chosen
  columns are pseudonymised by a profile with the same keys as the documents
  ([dataset pseudonymisation](../how-to/dataset-pseudonymisation.md)).
- **Not supported:** Word, OpenDocument, e-mail (`.eml`, `.msg`), HTML, plain
  text, images, spreadsheets. The plan for them is in
  [roadmap: backbone and UI](roadmap-backbone-and-ui.md#3-any-mime-ingest).
- **Sources stay outside.** A connector or orchestrator (the Nextcloud connector
  in `connectors/`, NiFi per [ADR-0001](adr/0001-nifi-orchestration.md))
  calls `/ingest` like any other client; Wordsworth knows nothing about where a
  file came from beyond the `source_url` it is told.

Wordsworth computes the file's sha256 itself and records it in the `register`
audit record. One stored object is one document: the same bytes uploaded again
do not make a second document. The original is **sealed** before it reaches the
object store: AES-256-GCM under its own data key, which is wrapped by a
key-encryption key in OpenBao Transit
([ADR-0008](adr/0008-envelope-encryption-of-originals.md)).

## 2. Text extraction

One function, `positioned_text` (`src/wordsworth/pdf_text.py`, pypdfium2),
produces the text that detection reads, that is stored, that is indexed and
that the box map searches. Because it is one function, a value detection finds
is always present in the text the box map looks in. pdfium is not thread-safe;
every use of it runs under one lock per process (`src/wordsworth/pdfium_lock.py`).

## 3. Detection: rules, lists, then the model

Detection runs in layers, in this order (`ReversibleAnonymizer.anonymize` in
`src/wordsworth/pseudonymizer.py`):

| # | Layer | What it finds | How | Where |
|---|---|---|---|---|
| 1 | Deterministic rules | BSN, IBAN, e-mail, postcode | regex plus validation: the BSN eleven-test, IBAN mod-97; a postcode after `Postbus` is an organisation's address and stays | `src/wordsworth/detectors.py` |
| 2 | The model | names, places, organisations, dates, phone numbers | OpenAnonymiser over HTTP: spaCy `nl_core_news_lg` plus GLiNER `urchade/gliner_multi_pii-v1`, the document split into chunks on line boundaries | `src/wordsworth/openanonymiser_driver.py` |
| 3 | Dutch names with particles | first name from a gazetteer + particle (`van`, `ter`, …) + surname | gazetteer + regex | `src/wordsworth/particle_names.py` |
| 4 | Detection lists | values always to replace (deny), then never to replace (allow), per type, each rule with a reason | JSON in git, `lists/`; the hash of the lists in force goes into the `anonymize` audit record | [detection lists](../how-to/detection-lists.md) |
| 5 | Public names | provinces, municipalities, places, countries and government bodies from open registers stay readable where the context is a place or a body | list + context | `src/wordsworth/public_names.py`, `lists/public-names.json` |

That full set of layers is what the reversible (pseudonymise) driver runs, and
it is how the pilot dossier was processed. The irreversible driver runs the
rules and the deny list, then lets the service replace the model's findings
itself, so allow lists, public names and the particle-name layer do not apply
there (`OpenAnonymiserAnonymizer`).

The model runs in its own service, so no torch, GLiNER or NER model lives in
Wordsworth, and OpenAnonymiser's EUPL licence does not reach Wordsworth's MIT
code. (Wordsworth does use spaCy's small Dutch model, in-process, only to pick
the nouns that name a topic.)

**If the service does not answer, the document stops.** It is reported as
`retryable`, and nothing of it is anonymised or indexed until it is processed
again. It never passes through with only the rules applied.

Dates (`DATE_TIME`) are detected and replaced like the other types. A date on
its own is rarely personal data, so whether it must go depends on the use;
there is no setting yet to leave dates in.

The same layers are being moved into a detection library shared with Lantri,
so a fix in one product reaches the other:
[shared anonymisation base](shared-anonymisation.md).

## 4. Replacement: anonymise or pseudonymise

Each detected value is replaced in the text. An installation runs in one of two
modes (`WORDSWORTH_REVERSIBLE`, `src/wordsworth/config.py`):

| | Anonymise (default, irreversible) | Pseudonymise (reversible) |
|---|---|---|
| A value becomes | a typed placeholder: `[BSN]` from the rules, the model service's own placeholder for its types | `[PERSON:fc796423]` |
| Same value, same code | no | yes, within a type and a domain |
| Stored next to the text | nothing | the value, encrypted |
| Can be revealed | never | with a grant, per type |
| Anonymised PDF | no (needs a box map, which needs the values) | yes |

The mode is a setting of the installation, not a choice per upload. A choice
per request is in the [plan](roadmap-backbone-and-ui.md#1-api-backbone).

**How a pseudonym is made.** The value is first normalised per type (profile
`n1`, `src/wordsworth/normalization.py`: `123.456.782` and `123456782` are one
BSN; `1404 GZ` and `1404GZ` one postcode). The code is the first 8 hex
characters of an HMAC-SHA256 over `TYPE:normalised value`, under the data key of
that type in that domain (`src/wordsworth/pseudonymizer.py`, `_token`). So one
person gets one code across every document in the domain, and the code says
nothing about the value. One token per type, also where a combination of types
identifies someone ([ADR-0007](adr/0007-one-token-per-type.md)).

**The keys.** Each type in each domain has its own 256-bit data key. The
original spelling of each value is stored AES-256-GCM-encrypted under that key
(`src/wordsworth/crypto.py`, `src/wordsworth/mapping_store.py`). Data keys are
stored only wrapped by a key-encryption key in OpenBao Transit, and keys are
versioned: a rotation leaves old values readable under their old key id
([ADR-0002](adr/0002-key-management.md)). A **domain** is the unit an
organisation owns: its own data keys. Originals can have a key-encryption key
per domain (`WORDSWORTH_ORIGINALS_KEK_BY_DOMAIN`); the pseudonymisation keys of
all domains share one key-encryption key (`WORDSWORTH_TRANSIT_KEK`). The
normalisation version is stored with each encrypted value.

**Readable view.** `?view=legible` turns codes into numbered placeholders
(`[PERSOON 1]`, `[LOCATIE 1]`) with a legend; the stored text stays as it is
(`src/wordsworth/legible.py`).

**Where the keys are going.** A separate key-and-reveal service that alone
holds the keys, the encrypted values and the reveal decision is built and
deployed, but Wordsworth does not use it yet: the cutover is in progress
([ADR-0009](adr/0009-separate-key-and-reveal-service.md),
[key service](../how-to/key-service.md)). Key export comes after the cutover
([export keys](../how-to/export-keys.md)).

## 5. The index holds codes only

What reaches OpenSearch is the replaced text: codes, never values
(`src/wordsworth/opensearch_index.py`). The same replaced text is embedded
with `bge-m3` through a local Ollama (`src/wordsworth/embedder.py`): the
vectors, too, are computed from codes. A failed embedding is a hard error,
never an empty vector. The index also carries the document's dossiers and
topics, and passages of the text.

A consequence worth knowing: a word the detector wrongly took for personal data
is replaced in the index too, and so cannot be found by search.

## 6. Search, rank and ask

- **`/search`**: BM25 with a Dutch analyser (stop words, stemming) plus
  substring n-grams for compounds.
- **`/hybrid`**: BM25 and vector search (kNN over whole-document vectors) run
  separately and are fused with Reciprocal Rank Fusion. The order of the hits
  is the fused rank; the `score` field is not what they are sorted by.
- **`/ask`**: a question answered by a local language model from the
  documents search finds in a dossier: whole texts by default, or their best
  passages (`WORDSWORTH_ASK_SOURCES=passages`, as in the pilot installation),
  always sized to fit the model's 4,096-token window; the answer cites the
  documents it used ([how-to](../how-to/ask-passages-and-rerank.md)).
- **Topics**: the documents of a dossier clustered by average linkage (UPGMA)
  over their embeddings, the approach `zeef` uses, and named by the terms that
  set each group apart (TF-IDF); a local language model can propose a better
  name ([topics](../how-to/topics.md)). A topic narrows a search; it never
  changes a score.
- `/search`, `/hybrid` and `/ask` are always scoped: a `dossier`, or `alle`
  for all of them. `/export/ranking.csv` is not scoped yet.

## 7. Reveal, with rights

In reversible mode a person can see the real value behind a code, one type at a
time ([grants](../how-to/grants.md)):

1. An issuer (a label on `WORDSWORTH_GRANT_ISSUER_LABELS`)
   issues a **grant**: a recipient, the types it may reveal, and normally one
   document and an expiry. A grant can also be expressed as a privacy
   protection level or through a role.
2. The recipient calls `POST /documents/{id}/reveal` (text) or `/reveal.pdf`
   with the grant id and the types. The caller must be the grant's recipient;
   the grant is checked before anything about the document is read, and every
   refusal looks the same.
3. Only codes registered for that document resolve. Each value is decrypted
   under its key, and the response lists what was revealed and what was
   withheld, per legal basis.
4. A `deanonymize` record goes into the audit trail: who, which grant, which
   types, which codes. Never a value.

Who may read the corpus at all is a separate list
(`WORDSWORTH_CORPUS_READ_LABELS`), and people can log in through an identity
provider with rights per group ([access identity](../how-to/access-identity.md),
[roles](../how-to/roles.md)).

## The audit chain

Every audit record holds the hash of the record before it and its own hash,
SHA-256 over the previous hash and the record's canonical content
(`src/wordsworth/audit.py`, `append`). Changing or removing any record breaks
every hash after it; `verify_chain` walks the whole chain and names the first
record that does not match. The table is append-only: no code updates or
deletes an audit record.

What is in a record: the document id, the step, the state before and after, a
timestamp, and a payload of ids and counts; the `anonymize` and `reanonymize`
records also carry the detection statistics per layer and type and the hash of
the detection lists in force. What is never in it: a
value, a passage of text, a key. `GET /documents/{id}` returns a document's
records as `steps`.

Verification and an export to write-once object storage exist as functions
(`audit.verify_chain`, `src/wordsworth/audit_export.py`); neither has an HTTP
route or a command of its own yet.

## 8. The anonymised PDF and its box map

In reversible mode, processing also builds a **box map** for each document
(`src/wordsworth/pdf_redaction.py`, `compute_box_map`): for every code in the
text, the value is decrypted in memory, every spelling it stands for is
located in the page's character boxes, and the rectangles are stored with the
code and the hash of the detection lists in force. The values themselves are
not stored in the box map.

If any value cannot be located on the page, there is **no box map and no PDF**
for that document, and a `value-not-located` audit record says so. A PDF with
one value left visible is never served.

`GET /documents/{id}/redacted.pdf` then renders the PDF
(`src/wordsworth/pdf_render.py`): each page rasterised at 300 dpi, the boxes
painted into the pixels, a label such as `[PERSOON 1]` on each box, and an
invisible text layer for everything that was not replaced. Nothing is copied
from the source file: no metadata, no annotations. The render is cached.
`/reveal.pdf` is the same render with the boxes of the granted types left
out, so those values appear from the original page; it is never cached.

When the detection lists change, a box map made under the old lists answers
`409 stale` until the document is processed again
([the anonymised PDF](../how-to/pdf-redaction.md)).

## 9. Deleting

Deleting a document removes its content and keeps its history: the stored
text, the index entry, the pseudonyms, the encrypted values, the box map and
renders, the grants, and the sealed original, whose data key is destroyed so
any copy left in a backup can no longer be read (crypto-shredding). The
`documents` row and its audit records stay; one `deleted` record holds ids and
counts ([deleting documents](../how-to/deleting-documents.md)).

## What runs where

| Component | Role | Licence |
|---|---|---|
| Wordsworth API (FastAPI) | the pipeline, the API, the console | MIT |
| PostgreSQL | documents, audit chain, encrypted values, wrapped keys, grants, box maps | PostgreSQL |
| S3-compatible storage (SeaweedFS, Ceph RGW) | sealed originals, rendered PDFs | Apache-2.0 / LGPL |
| OpenSearch | BM25 and vector index | Apache-2.0 |
| Ollama with `bge-m3` (and a small LLM for `/ask` and topic names) | embeddings, local generation | MIT / model licences |
| OpenAnonymiser | the model layer of detection, over HTTP | EUPL-1.2 |
| OpenBao | key-encryption keys (Transit) | MPL-2.0 |
| ocrmypdf / Tesseract | OCR recovery of scans | MPL-2.0 / Apache-2.0 |

Every adapter sits behind a protocol (`Anonymizer`, `KeyProvider`,
`MappingStore`, `ObjectStore`, the search index, `Embedder`, `OcrEngine`), so
each backend can be swapped without touching the pipeline. Tests use
in-process stand-ins for all of them; so does the
[local demo](../how-to/local-demo.md).
