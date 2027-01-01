---
status: draft
last_reviewed: 2027-01-01
---

# Roadmap: API backbone, web UI and more evaluation

Mark, 1 January 2027: Wordsworth becomes an API backbone for Lantri and maybe
more, goes out as a community project, and needs an intuitive UI over that API
to anonymise, pseudonymise or rank documents, with keys exportable; any file
type in, stored as codes and embeddings, out in any form (data autonomy); and
much more evaluation, because so far it is one Woo dossier.

This page is the plan with an estimate per piece. Nothing in it is built yet,
except where it says *today*. Each piece that changes a promise (what is
anonymised, who may see what, what a code resolves to) gets its own OpenSpec
change before any code. The items are also in
[`roadmap.yml`](../reference/roadmap.yml) under the phase `backbone`.

## The dates

At the current pace (see [how the estimate is made](#how-the-estimate-is-made)).
"Likely" assumes two build tracks and Mark's review within two days; "late"
is what one more failed review round or one extra split per piece costs.

| # | Milestone | Likely | Late |
|---|---|---|---|
| M0 | Documentation community-ready (README, how it works, API reference, four how-tos, limits and evaluation) | 1 Jan 2027, this change | |
| M1 | Community basics: contribution guide, security policy, issue templates, one-command demo | Fri 8 Jan | Fri 15 Jan |
| M2 | API backbone v1: versioned `/v1`, anonymise or pseudonymise chosen per request, API key bound to a domain | Fri 22 Jan | Fri 5 Feb |
| M3 | Three more public Woo dossiers measured | Fri 29 Jan | Fri 12 Feb |
| M4 | Web UI v1 on PDFs: upload, anonymise, pseudonymise, search and rank, downloads | Fri 12 Feb | Fri 26 Feb |
| M5 | Five dossiers measured, one report across all of them | Fri 19 Feb | Fri 5 Mar |
| M6 | Keys in the key service (cutover done) | Fri 12 Feb | Fri 5 Mar |
| M7 | Key export, API and UI | Fri 5 Mar | Fri 26 Mar |
| M8 | Any MIME in: text, HTML and images; then Office and OpenDocument; then e-mail | 19 Feb / 5 Mar / 12 Mar | 5 Mar / 26 Mar / 2 Apr |
| M9 | Corpus export as codes and embeddings; more output formats | Fri 26 Mar | Fri 23 Apr |

**Everything on Mark's list: end of March 2027, late end of April.** The first
version Mark can use himself (UI over the API for the three core tasks, on
PDFs) is **mid-February**. Key export is **early March**, because it waits on
the key-service cutover.

## 1. API backbone

**Today.** One HTTP API (FastAPI, OpenAPI at `/docs`) covering ingest, reading,
search, reveal, grants, roles, datasets and deletion
([API reference](../reference/api.md)). It is not versioned. Anonymise or
pseudonymise is a setting of the whole installation
(`WORDSWORTH_REVERSIBLE`), not a choice per request. A pseudonymisation domain
can be given per upload, but nothing binds a caller to its own domain, so one
installation cannot yet safely serve two organisations or products.

**To build.**

| Piece | What | Size | Promise change |
|---|---|---|---|
| 1a | `/v1/...` for every route, old paths kept as aliases; an OpenAPI contract test that fails on an unannounced change | S | no |
| 1b | `mode=anonymise\|pseudonymise` per upload. Anonymise: the values are never stored, so they can never be revealed; the box map is built from the detections during processing, so anonymised uploads get a PDF too | M | yes |
| 1c | An API key or identity bound to one or more domains; every read, search and reveal scoped to them | M | yes |
| 1d | `POST /v1/anonymise/text`: text in, anonymised text and the spans (type, start, end) out, nothing stored. For callers that only need the detection, such as Lantri's pre-send check | S | yes |

**How Lantri fits.** The [shared anonymisation base](shared-anonymisation.md)
recommends option (c): the deterministic detection (patterns, validation,
normalisation, lists, the test set) in one MIT package `nl-pii-core`, vendored
into both products, and OpenAnonymiser unchanged as the model layer on one
digest. The backbone does not replace that; it sits on top of it:

- **Detection is shared as a library** (`nl-pii-core`), because Lantri checks
  every outgoing request in-process and cannot make that a network call.
- **The document work is shared as a service** (this API): ingest, storage with
  sealed originals, keys, search, anonymised PDFs, the audit trail.
- **One code base, one instance per product or organisation.** Lantri's own
  design allows no shared or hosted recogniser: each product runs its own
  instance in its own namespace
  (theauditflow `openspec/changes/add-pseudonymisation/design.md`). The same
  holds for a Wordsworth backbone: Lantri would run its own instance with its
  own keys and domain, not call Wordsworth's.

Lantri already reads DOCX, XLSX, PPTX, ODT, text and images
(theauditflow `src/theauditflow/extract/`). Under EUPL-1.2 that code cannot go
into MIT Wordsworth unless Mark, as its sole author, relicenses it, the same
question as for `nl-pii-core` ([#680](https://github.com/MWest2020/wordsworth/issues/680)).

**Dependencies.** 1c before any second organisation or product uses an
instance. `nl-pii-core` steps 1 and 2 (package and shared test set) can run
alongside; step 5 (Wordsworth takes the broader patterns) is a promise change
and is measured on the new dossiers of section 7.

**Estimate.** 1a + 1b + 1c + 1d: M overall per piece, two to three weeks:
**22 January, late 5 February.**

## 2. Web UI

**Today.** The console (`/console`, server-rendered HTML, [the
console](../how-to/console.md)) reads an existing corpus: dossiers, documents
with their codes marked, search with the matching passage, topics, the
anonymised PDF, reveal with a grant, sharing, roles. It cannot upload, cannot
choose a mode, and cannot export keys.

**To build,** on the console rather than as a separate app: every page already
passes the same checks as the API, and a second front end would be a second
door to keep in step.

| Piece | What | Size | Depends on |
|---|---|---|---|
| 2a | **Upload**: choose files and a dossier, choose anonymise or pseudonymise, see the state of each file as it goes | M | 1b |
| 2b | **Results**: per document the anonymised text, the PDF, the counts per type; per dossier a ZIP download | S | 2a |
| 2c | **Search and rank** page: today's search plus a ranking export scoped to the dossier (the current CSV export has no scope) | S | |
| 2d | **Keys** page: export a domain's keys for a receiving public key, see past exports | S | section 5 |
| 2e | A usability round: Mark and one key user do the three tasks on the synthetic demo; findings fixed | S | 2a–2c |

**Estimate.** M to L in total. 2a–2c and 2e after the API pieces:
**12 February, late 26 February.** 2d follows key export: **5 March.**

## 3. Any-MIME ingest

**Today.** Documents: PDF only, born-digital or scanned (OCR with `ocrmypdf`,
local). Datasets: CSV through `/datasets/pseudonymize`. Anything else ends in
`failed`.

**Approach.** Convert to PDF first, then run the pipeline unchanged. One path
means every format gets the same detection, the same box map and an anonymised
PDF, and the audit trail records the conversion. A format with no sensible
page (a spreadsheet, an e-mail body) still gets a PDF rendering, and its
original is kept sealed.

| Stage | Formats | How | Size | Likely |
|---|---|---|---|---|
| 3a | plain text, Markdown, HTML, PNG, JPEG, TIFF | text and HTML rendered to PDF; images to PDF, then OCR | M | 19 Feb |
| 3b | DOCX, DOC, ODT, RTF, XLSX, ODS, PPTX | a converter service (LibreOffice headless, MPL-2.0) in its own container, reached over HTTP like OpenAnonymiser, no network egress | M | 5 Mar |
| 3c | e-mail: EML, MSG | the body as one document, each attachment as its own document linked to it, through 3a and 3b | M | 12 Mar |

Per stage: a licence check of each new component, a synthetic fixture per
format, and the detection measured on real files of that format before it is
switched on. Converting changes what gets anonymised, so each stage is a
promise change.

## 4. Storage as codes and embeddings

**Today.** Per document: the sealed original (object store), the text with
codes (PostgreSQL), the index entry with the same text and a `bge-m3` vector
computed from that text, plus passages (OpenSearch), and the encrypted values
and wrapped keys (PostgreSQL). Nothing in the index or the vectors was computed
from a clear value. None of it can be exported except the texts (ZIP).

**To build (M).** `GET /v1/export/corpus`: per dossier a JSON Lines file with
per document the text with codes, the spans (type, start, end, code, never the
value), the vector and the passage vectors with the model name, and the audit
trail. This is what an organisation takes with it to another system, together
with its keys (section 5). Whether every vector already records its model
version is checked in the change. **26 March, late 23 April,** together with
section 6.

## 5. Key export

**Today.** Not built ([export keys](../how-to/export-keys.md)). The design is
the OpenSpec change `key-export-escrow`: keys re-wrapped under a receiving
public key, a signed bundle with the encrypted values and the token registry,
import into another key service, only for a `beheerder`, every export audited.

**What it waits on.** The cutover to the key service, still open:
`key-service-cutover-operations` (13 open tasks), `key-service-cutover-access`
with reveal moving to the service, the switch (frozen until after 7 January
2027) and dropping the old tables. The proposal also puts the export after
`search-by-value`; this plan proposes to build the export first, because Mark
asked for it and search-by-value does not need it.

| Piece | Size | Likely |
|---|---|---|
| cutover operations | L | 29 Jan |
| cutover access, reveal in the service | M | 5 Feb |
| switch, verify, drop the old tables (at night, with the rollback copy ready) | S | 12 Feb |
| key export and import | M | 26 Feb |
| UI keys page (2d) | S | 5 Mar |
| search by value (after export) | M | 19 Mar |

The key-service cutover has already slipped once: it was split after two
failed architect reviews and has been in progress since late November. If it
slips again, key export moves with it; that is the main risk in this plan.

## 6. Output formats

**Today:** the text with codes or with numbered placeholders (JSON), a ZIP of
texts, the anonymised PDF, the reveal PDF, a ranking CSV, a pseudonymised CSV,
document metadata with the audit trail (JSON).

**To build (M):** the corpus export of section 4 (JSON Lines); Markdown and
plain text per document with a legend; a spans file per document for tools
that want to apply their own replacement. Anonymised DOCX or ODT in their own
layout is L and left out: the anonymised PDF is the default output for every
format. Whether Woo publication metadata (DiWoo) is wanted as an output is a
question for the first organisation, not for now.

## 7. More evaluation

So far everything comes from two publishers, and the end-to-end run is one
dossier ([limits and evaluation](limits-and-evaluation.md)). The goal: three to
five more **public** Woo dossiers from different kinds of bodies, measured the
same way, so the numbers say something about Woo documents in general and not
about one template.

**Candidates.** `robots.txt` read on 1 January 2027; the terms of use, and
where exactly each body publishes its Woo decisions, are checked and written
down in `check.json` before anything is fetched
([the pilot gate](../reference/evaluation.md#the-published-dossier-pilot-ingest-records-source)).

| # | Body | Kind | Site | `robots.txt` |
|---|---|---|---|---|
| 1 | a ministry (Woo decisions with their documents) | central government | `rijksoverheid.nl` | no disallow for any agent |
| 2 | Gemeente Rotterdam | large municipality | `rotterdam.nl` | allowed, except `/api/` |
| 3 | Gemeente Utrecht | large municipality | `utrecht.nl` | allowed, except CMS paths |
| 4 | Provincie Zuid-Holland, Noord-Brabant or Overijssel | province, not Gelderland | `zuid-holland.nl`, `brabant.nl`, `overijssel.nl` | allowed, except `/aspx/` or `/bin/` |
| 5 | a water board or an implementing agency | other body | to be found | to check |

Not usable, or to check by hand: `open.overheid.nl` (`Disallow: /` and 401),
`amsterdam.nl` (`Disallow: /` for every agent), `gooisemeren.nl` PDFs
(`Disallow: /*.pdf$`), `bestuur.gooisemeren.nl` (proof-of-work challenge),
`noord-holland.nl` (disallows `?hid=pdf` links, which may be how it serves
PDFs), `provincie-utrecht.nl` and `denhaag.nl` (answered 403).

With three: 1, 2 and 4. Each is one decision with its documents, 50 to 300
documents, fetched with the existing `scripts/eval/fetch_woo_corpus.py`
(identifies itself, waits between requests, records the source per document),
and ingested into a separate evaluation database, never into the pilot's
production corpus. Published documents only: unpublished ones stay out, as
decided on 7 December 2026.

**What is measured per dossier**, the same as for the existing ones so the
results line up:

1. The pipeline: end states, share of scans and OCR, failures by class, time
   per document.
2. Leftover identifiers in the index, by checks that need no annotation: BSN
   eleven-test, IBAN mod-97, e-mail, phone, postcode with house number
   ([meting 01](meting-woo-corpus-01.md)).
3. Gold on about 30 excerpts (about 500 spans) with the
   [annotation guidelines](../reference/pii-gold-woo.md), a second annotator on
   8 of them; precision, recall and leaks per type and layer
   ([meting 09](meting-pii-woo-09.md)).
4. Over-detection: codes per 100 words, the most frequent wrongly replaced
   words.
5. Anonymised PDFs: share with a box map, `value-not-located` count, replaced
   text visible (must be 0).
6. Ranking: a known-item collection from file names where the publisher has
   them, plus five questions written before the first search, by Mark or a key
   user if possible.
7. Regression across dossiers: a list change made for one dossier is measured
   on all of them before it is kept.

**Cost per dossier.** Fetching under an hour. Processing about 1 hour of
cluster CPU per 100 documents (200 took 2 h 02 min). Annotation, second
annotator and report by agents: about 2 to 4 million tokens. Mark: about half
an hour to read the report and, ideally, write the five questions. For five
dossiers: 10 to 20 million tokens and one to two days of cluster CPU.

**Estimate.** Sources checked in the week of 4 January; three dossiers by
**29 January**, five by **12 February**, one report over all of them by
**19 February** (late: 5 March).

## 8. Community readiness

**Today.** MIT licence with a NOTICE and third-party licences; the contract
in [AGENTS.md](../../AGENTS.md); docs in English for everything a newcomer
reads first (since this change); a local demo on synthetic data; no document
text in the repository (gold sets hold offsets and hashes only).

**To build (S each, week of 4 January):**

- `CONTRIBUTING.md` for people: how to run the tests, the docs contract,
  OpenSpec for promise changes, the MIT rule for dependencies. AGENTS.md is
  written for agents and mentions the maintainer's own tooling.
- `SECURITY.md`: how to report a vulnerability, and that no real personal data
  goes into an issue.
- Issue and pull-request templates.
- A one-command demo (a compose file with PostgreSQL and the demo server), so a
  newcomer needs no local PostgreSQL. It can only be tested in CI here.

**Decisions before going wider:** branch protection on `main` (now off by
choice), who besides Mark may merge, and a public hosted demo on synthetic
data (a new public site needs Mark's explicit go). And the model layer: the
OpenAnonymiser image Wordsworth runs does not match a tagged source commit
([shared anonymisation](shared-anonymisation.md#1-feiten)); a community needs
to be able to rebuild it.

## How the estimate is made

- **Pace.** 137 merged pull requests in November 2026, 59 in December. A
  change of size M (proposal, build, review, production) has taken about a
  week, for example `public-names-are-not-pii` and `box-every-spelling` in the
  last week of December. An L takes three to four weeks, and the key-service
  cutover shows it can take longer when a change has to be split.
- **Sizes.** S: a day or two. M: about a week. L: three to four weeks.
- **Who.** AI agents build, review and measure; Mark reviews promise changes
  and gives the word for production. His review is the bottleneck: a piece
  waiting on him does not move.
- **Tracks.** Two build tracks at once: the product surface (sections 1, 2, 3,
  4, 6) and key custody (section 5). Evaluation (section 7) and `nl-pii-core`
  run beside them, because they are mostly measurement and a separate
  repository. With one build track the end date moves out by about four weeks.
- **Tokens.** S 0.5 to 1 million, M 2 to 4 million, L 6 to 10 million,
  measurement included (the scale of the shared-anonymisation plan). Product
  surface about 25 to 45 million, key custody 15 to 25 million, evaluation 10 to
  20 million, `nl-pii-core` 20 to 35 million: **about 70 to 125 million tokens
  over thirteen weeks**.

## What can be shown next week

| Can be shown | Where |
|---|---|
| The documentation: what Wordsworth is, how it works with a diagram, every endpoint with examples, four how-tos, the limits | the repository on GitHub |
| The demo on synthetic data: console, search by words and meaning, topics, the anonymised PDF, a reveal with a grant, the audit trail of a document, the OpenAPI docs | a laptop with PostgreSQL, about ten minutes ([quick start](../../README.md#quick-start-the-demo-on-synthetic-data)) |
| The real pilot dossier in the console: search, the matching passage, anonymised PDFs for 404 of 408 documents, topics named by a local model, questions with `/ask` | Mark's own screen only (production, not public) |
| The honest numbers and what is not tested | [limits and evaluation](limits-and-evaluation.md) |
| The shared anonymisation base for Wordsworth and Lantri, and this plan with dates | [shared anonymisation](shared-anonymisation.md), this page |
| Contribution guide and security policy, if M1 is merged by then | the repository |

**Not yet:** uploading from a browser, choosing anonymise or pseudonymise per
document, key export, files other than PDF, a hosted public demo.

## Questions for Mark

Each has a default that applies if there is no answer; each is an issue
labelled `waiting-on-mark`.

1. **Lantri and the backbone: one code base, one instance per product**, and
   Lantri keeps using `nl-pii-core` for detection rather than calling a
   Wordsworth instance. Default: yes.
   ([#682](https://github.com/MWest2020/wordsworth/issues/682))
2. **Key export before search-by-value** in the key-service chain. Default:
   yes. ([#683](https://github.com/MWest2020/wordsworth/issues/683))
3. **Evaluation sources**: the candidates above, starting with a ministry,
   Rotterdam and a second province, in a separate evaluation database.
   Default: yes. ([#684](https://github.com/MWest2020/wordsworth/issues/684))
4. **Going wider**: `CONTRIBUTING.md`, `SECURITY.md` and templates now; branch
   protection and a hosted public demo only on your word. Default: the files
   yes, the rest unchanged. ([#685](https://github.com/MWest2020/wordsworth/issues/685))
