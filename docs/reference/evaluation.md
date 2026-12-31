---
status: draft
last_reviewed: 2026-12-07
---

# Evaluation run

wordsworth's IR evaluation (`wordsworth.eval`) computes R-Precision, Recall@10,
MAP, and NDCG@10 for the BM25 and hybrid configurations over a standard test
collection (TREC qrels + TSV queries), e.g. the thesis's 47 queries and
relevance judgments.

## Running

```
python -m wordsworth.eval.run --qrels qrels.txt --queries queries.tsv \
    --config bm25,hybrid [--k 10]
```

The report prints the four aggregate metrics per configuration.

## Precondition: id matching

The qrels reference documents by their native identifier; wordsworth assigns
its own uuid. **The evaluation corpus MUST be ingested with `object_key` equal
to the qrels' document ids.** The ranker adapters return `object_key`, so the
ranked ids and the qrels ids share one namespace. This is an operator
responsibility when loading the corpus — it is not solved in code, and a hit
without an `object_key` is a hard error (no silent fallbacks).

## Runtime requirements

- **BM25** (`--config bm25`): a running OpenSearch with the corpus indexed.
- **Hybrid** (`--config bm25,hybrid`): additionally local bge-m3 embeddings via
  Ollama. Everything runs locally — no cloud APIs in the critical path.

The run is deterministic and read-only: it writes nothing to the corpus, the
index, or the audit trail.

## Operator tooling

`scripts/eval/` holds the run scripts: `ingest_eval_corpus.py` (register a
corpus keyed on the qrels doc ids and push it through the pipeline into a
dedicated index) and `make_smoke_collection.py` (a synthetic pipe-cleaner
collection). See `scripts/eval/README.md` for the end-to-end procedure and
infrastructure notes.

## PII-detection evaluation

Separate from ranking quality: how well does the *deployed* detection seam find
PII? `wordsworth.eval.pii` scores the same `Entity` objects the pipeline uses
against a gold corpus.

```
python -m wordsworth.eval.pii_run gold.jsonl [--layers deterministic,openanonymiser] [--json]
```

- **Gold format:** JSONL, one document per line:
  `{"id": "...", "text": "...", "entities": [{"start": 10, "end": 25, "type": "PERSON"}]}`
  (character offsets, half-open, upper-case types; spans must be in range and
  non-overlapping — a malformed line is a hard error). Gold text never lives
  in the repo: `tests/fixtures/pii_gold_synthetic.jsonl` is a synthetic
  10-document smoke set with invented names and test BSNs, and the labelled
  set of 29 published Woo excerpts is committed as offsets and hashes only and
  rebuilt from the public PDFs (`docs/reference/pii-gold-woo.md`).
- **Metrics:** precision / recall / F1 per type and overall, at **span** level
  (exact start/end/type) and **token** level (a whitespace token of a gold span
  counts when a same-type prediction covers it, so `van Dijk` for `Janine van
  Dijk` scores 2/3 recall); **`leaks`** = gold entities with no overlapping
  prediction of any type — the number that matters for the index invariant;
  **per layer** (`deterministic`, `openanonymiser`), each layer scored alone.
- **Runtime:** `--layers deterministic` runs offline; the `openanonymiser` layer
  needs the service at `WORDSWORTH_OPENANONYMISER_URL` (local, no cloud). A
  service failure is a hard error, never an empty result. Read-only: nothing is
  ingested, indexed or audited.
- **Offsets from the service** are relative to the text without its leading
  whitespace (#605), so on a text or chunk that starts with whitespace the
  `openanonymiser` layer scores lower than it detects. Meting 09 reports both
  numbers. Decided on 7 Dec 2026 (the default of #605): handled on the
  evaluation side only; the driver is unchanged.

### The `dutch_particle_name` layer (particle-names-measured)

Both `pii_run` and `overdetection_run` (above, and below for the latter) accept
`dutch_particle_name` as an explicit, opt-in fourth layer
(`src/wordsworth/particle_names.py`):
`--layers deterministic,openanonymiser,dutch_particle_name`. Both CLIs'
`--layers` default stays `deterministic,openanonymiser` — an existing
invocation without the flag is unaffected.

**Before/after on the generated corpus, and it is circular.** Attempted
2026-11-06 on 500 documents from `scripts/eval/generate_ground_truth.py`
(`python scripts/eval/generate_ground_truth.py /tmp/gt --count 500`), whose
`VOORNAMEN` (`eval/synthetic.py`) are the same source `data/voornamen.json`
draws its gazetteer from — so this comparison is circular, not a claim about
real names:

- before, `python -m wordsworth.eval.pii_run /tmp/gt/gold.jsonl --layers deterministic,openanonymiser`: **not run**
- after, same command plus `,dutch_particle_name`: **not run**

Both need `WORDSWORTH_OPENANONYMISER_URL`; in this build the service was
unreachable (`httpx.ConnectError: [Errno 111] Connection refused` from the
`openanonymiser` layer's own call, not from a reachability probe — `pii_run`
has none, by design: a service failure is the documented hard error, never a
silent fallback). No PERSON number is recorded standing in for either side.

**Full-pipeline recall on names outside the gazetteer's source.** Ten
documents, one `<first name> <particle> <last name>` PERSON span each, built
so the first name is never one of the twelve entries in `data/voornamen.json`
— checked against `particle_names.load_gazetteer()` before use:
`Sanne`, `Daan`, `Noor`, `Milan`, `Eva`, `Sven`, `Iris`, `Thijs`, `Femke`,
`Bram`, each as `"<name> <particle> <surname> nam deel aan het overleg."`
(particles cycled through `van der`, `van den`, `van`, `de`, `ter`, `ten`).
Measured 2026-11-06, `--layers deterministic,dutch_particle_name` (offline,
the `openanonymiser` layer below could not run):

```
documents=10  gold_entities=10  leaks=10
overall/span: P=0.000 R=0.000 F1=0.000
  PERSON         P=0.000 R=0.000 F1=0.000  tp=0 fp=0 fn=10
```

The `per_layer` breakdown is empty: nothing was detected by any layer, so
there is nothing to break down by layer. Zero recall is exactly what
design.md predicted — the rule is anchored on the gazetteer and cannot match
a first name outside it. The only layer on this seam that could find these
names is `openanonymiser`, so the full-pipeline number (adding that layer) is
**not run**, for the same unreachable-service reason as the before/after run
above.

Recall on real documents is unknown.

Update 2026-12-03: with the service reachable from the cluster,
[meting 08](../explanation/meting-overdetectie-08.md) ran this layer on the
fixture (it adds nothing there: its one name is one OpenAnonymiser already
finds) and [meting 09](../explanation/meting-pii-woo-09.md) on 29 published Woo
excerpts (one hit, exact, also found by OpenAnonymiser). Those are officials'
names in published text, so the sentence above still stands for unanonymised
documents.

The Gooise Meren miss is not closed by this change: document `1c87f856`
(pilot report, wordsworth #284) keeps its readable name until
`reanonymise-particle-name-documents` re-anonymises it.

## How the audit aggregate counts a person

Separate from the two evaluation CLIs above: how does the per-layer audit
aggregate (`DetectionStats`, built by `stats.add` in `pseudonymizer.py`) count
a `PERSON` detection? By value, never by offset — the same rule
`_pseudonymize_entities` already applies to replacement. Normally each
detection is one row. The exception is a bare first name detected next to the
full name of the same person (GLiNER sometimes returns both spans): the
full-name value's row is kept and the bare first name is dropped before the
aggregate loop runs, via `wordsworth/person_spans.py`, so that one person is
not counted twice. Two detections of the *same* value are still two separate
rows, unchanged from before this helper existed. Replacement in the text is
unaffected either way — `_pseudonymize_entities` keeps receiving every
detection, bare name included, so the index is never missing a value. See
`tests/test_person_spans.py`.

## Over-detection baseline (redaction-overdetection)

Separate again: not "does detection find PII" but "does detection find things
that are NOT PII" — ordinary Dutch words anonymised as ORGANIZATION, LOCATION or
DATE_TIME. `wordsworth.eval.overdetection` holds the fixture sentences and the
report format; `wordsworth.eval.overdetection_run` is the CLI that runs it
against the deployed seam and writes
[`docs/explanation/meting-overdetectie-07.md`](../explanation/meting-overdetectie-07.md).

```
python -m wordsworth.eval.overdetection_run gold.jsonl --lists lists --out meting-overdetectie-07.md
python -m wordsworth.eval.overdetection_run gold.jsonl --out meting-overdetectie-07.md
```

The first line measures with the current lists applied, the second without —
same gold corpus, same detection pass, only the lists behind it differ (meting
05's rule for isolating a list's effect). `gold.jsonl` is the same format as
`pii_run` above; `tests/fixtures/pii_gold_synthetic.jsonl` works for both.
`--layers` (default `deterministic,openanonymiser`, see above) selects the
detection seam for both sides the same way as `pii_run`; adding
`dutch_particle_name` and writing to a new `--out` is how
[meting 08](../explanation/meting-overdetectie-08.md) measured that layer.

- **Needs the service.** The baseline always calls OpenAnonymiser — the
  deterministic layer alone cannot even find these words; it has no
  ORGANIZATION/LOCATION/DATE_TIME detector. If
  `WORDSWORTH_OPENANONYMISER_URL` is unreachable the report says **"not run"**
  and shows no table — never a deterministic-only table standing in for the
  baseline, which would measure a different thing and call it the baseline.
- **Prints no values.** The report holds counts and type labels only: per-type
  precision/recall/leaks/false-positives, and how the five words
  (`statushouders`, `bewoners`, `woningcorporaties`, `juni`,
  `wereldvluchtelingendag`) are typed today, as a count per type. No document
  text, no detected value, ever appears in the output or its logs.
- **Label.** Every run is headed "what detection would do now on this text" —
  it re-runs detection over given text; it does not read what a past run
  produced.

## Generating a corpus whose answer we know

Measurement 01 ran on 31 documents: enough to find a bug, too little to carry a
percentage. `scripts/eval/generate_ground_truth.py` writes ~500 documents and,
from the same run, everything needed to score them:

```bash
python scripts/eval/generate_ground_truth.py /tmp/gt --count 500
python -m wordsworth.eval.pii_run /tmp/gt/gold.jsonl --layers deterministic
```

| file | read by |
| --- | --- |
| `documents/*.txt` | ingestion |
| `gold.jsonl` | `wordsworth.eval.pii_run` |
| `queries.tsv` + `qrels.txt` | `wordsworth.eval.run` |
| `manifest.json` | what was seeded, and the caveat |

One generation, two evaluations, the same documents — two corpora give two
numbers that cannot be held next to each other.

The offsets are recorded by the step that writes the text, not by an annotation
pass over it afterwards. Two sources of truth about the same 500 documents
disagree quietly, and in the direction that flatters the score.

**Seeded on purpose**, from what measurement 01 actually met: postcodes behind
`Postbus` (in the text, *not* in the answers — an organisation's contact address
is not personal data), text arriving with a token-shaped string in it, and the
full `GENDER + DATE + POSTCODE` quasi-identifier in part of the corpus.

`GENDER` and a bare year of birth are carried but are deliberately **not gold**:
no detector emits them, and scoring a detector on what it never claimed to find
measures us rather than it.

Measured on 2026-09-17 over 500 generated documents, deterministic layer only:

```
documents=500  gold_entities=1700  leaks=500
overall/span: P=1.000 R=0.706 F1=0.828
  BSN P=1.000 R=1.000 | EMAIL P=1.000 R=1.000
  IBAN P=1.000 R=1.000 | POSTCODE P=1.000 R=1.000
  PERSON P=0.000 R=0.000  (fn=500)
```

The 500 leaks are all PERSON: the deterministic layer has no name detector, so
this is a finding about the *absence* of the GLiNER layer in that run, not about
its quality. The 123 seeded `Postbus` postcodes produced **zero** false
positives — the exception previously demonstrated on two lines of text holds at
corpus scale.

And the limit, which also travels inside `manifest.json`: this text was written
by us and is more regular than administrative reality. A score here is a lower
bound for the machinery, not a prediction for production.

## A real corpus, and what it can and cannot settle

The synthetic collections above settle the *machinery*: the state machine, the
metrics, the id matching. They cannot settle whether the straat survives a
thousand real Dutch government documents, because they were written by us.

`scripts/eval/fetch_woo_corpus.py` fetches published Woo (Freedom of
Information) documents into a directory that `ingest_eval_corpus.py` and
`ingest_corpus.py` accept. Measured 2026-09-13, the national portal
`open.overheid.nl` is closed to machines (401 plus `Disallow: /`) and so is at
least one municipal site behind a proof-of-work challenge; the provincial portal
`open.gelderland.nl` allows it and holds 848 decisions with direct PDF links.
The fetcher identifies itself, waits between requests, and records provenance
per document — a corpus whose origin is unrecorded makes every measurement on it
untraceable.

**What such a corpus settles:**

- **The pipeline.** End states, throughput, and the share that lands in
  `UNPROCESSABLE_OCR`. On a six-document sample, five were born-digital and one
  was a scan with zero extractable text, so both the ordinary path and OCR
  recovery are exercised — which the synthetic fixtures do only by construction.
- **Where PII used to be.** A Woo document carries its exemption ground in the
  text: `[5.1.2e]` is the article covering personal privacy. That is a real
  label, in a real document, marking a place where a personal detail was
  removed — and therefore a place where detection should find nothing.

**What it does not settle, and this distinction matters more than the corpus:**

- **Ranking quality, judged.** Graded relevance for real questions needs a
  person. A *derived* collection does exist since 2026-10-03, see below; it
  measures ranking without anyone judging, with a stated bias.
- **Detection precision and recall.** `pii_run` needs a gold file with character
  offsets. A real corpus has no offsets, so it cannot produce precision, recall
  or a leak count — until someone annotates it. Since 2026-12-03 there is
  such a set: 29 excerpts of published Gelderland Woo documents, 507 spans,
  a second annotator on 8 of them ([meting 09](../explanation/meting-pii-woo-09.md),
  `docs/reference/pii-gold-woo.md`). Its recall is recall on what the
  publisher left in (officials acting in function, organisations, letterheads),
  not on what it anonymised.

"We have a real corpus now" reads easily as "we measure everything for real
now". It does not. The corpus buys reality about the pipeline, not about
quality.

**The measurement a real corpus does unlock**, and the one worth running: point
wordsworth at a published Woo decision and look at what was *not* anonymised. On
the sample above, one provincial decision still carried a direct telephone
number and two e-mail addresses alongside the names of officials acting in
function. Does our anonymisation find the personal data that the publishing
authority left in? That question is checkable against the published document,
needs no annotation, and is the reason this system exists.

## Ranking on the real Woo corpus (derived collection)

`scripts/eval/woo_ranking_eval.py herkomst.jsonl OUT` builds a collection from
what the publisher recorded and scores a ranker on it, read-only. The rules are
in `wordsworth.eval.woo_collection` and tested:

- **known-item:** each document's file name, stripped of ids, mail prefixes and
  file types, is a query; the documents whose names give the same query are
  its relevant set. Names with fewer than two subject words are skipped.
- **per decision:** the Woo decision page in `herkomst.jsonl`, its URL slug as
  the query, its documents as the relevant set.

Bias, stated before any number: title words favour keyword matching. The
collection is fair between two rankers fed the same queries; a win for a ranker
that leans on BM25 is the weaker claim.

Baseline, 2026-10-03, production index (194 of the 200 Woo documents linked;
the 6 unlinked are the OCR-recovered ones, which never got a file name; 116
known-item queries, 90 of them with a single document). Recall@8, the k `/ask`
uses, by length third of the known item:

| ranker | short (133-1303 chars) | middle (1319-3955) | long (4069-86352) | all |
|---|---|---|---|---|
| hybrid, production (RRF recall + cosine) | 0.692 | 0.103 | **0.000** | 0.219 |
| BM25 alone (reference) | 0.615 | 0.793 | 0.686 | 0.684 |

The production ranking does not find a long document by its own title, not once
in 35. BM25 has no such slope. That is the short-document bias of change
`long-documents-rank-fairly`, measured.

The runner scores hybrid search in three configurations side by side, explicitly
and not through the settings: final order `cosine` or `rrf`
(`WORDSWORTH_HYBRID_FINAL_RANK`), and the kNN half over whole documents or
passages (`WORDSWORTH_HYBRID_KNN`, candidate 2a), plus BM25 alone. Passage kNN
only sees documents that have passages, so its numbers mean something only
after `wordsworth-backfill-passages` has finished.

Outcome, 2026-10-05 (full index, all 200 Woo documents linked): the fused RRF
rank over BM25 and whole-document kNN is the default (Recall@8 by third
0.731 / 0.355 / 0.400). Passage kNN narrowed the length gap (0.538 / 0.387 /
0.514) but flipped the bias -- its top 8 for the windpark question were all
long documents -- so it is not used for search.

## The published-dossier pilot (ingest-records-source)

The MVP walking skeleton: **one published municipal publication, ingested as
one dossier**, run end to end (ingest → anonymize → rank → a person checks
both). Not a measurement of general quality — a scoped search in a dossier of
10 to 30 documents returns the one relevant document whatever the ranker
does, so the ranking step cannot fail on its own. The pilot proves the
pipeline runs on a real publication, nothing more.

The report for a pilot run is a copy of
[`docs/explanation/pilot-report-template.md`](../explanation/pilot-report-template.md)
with its fields filled in. The ranking-gate and PII-gate slots in that
template are Mark's alone — nobody else fills them, and a slot left empty is
reported as "not yet run", never as passed.

Published documents only — see the non-goal below.

| part | what |
| --- | --- |
| corpus | one municipal publication (e.g. Gooise Meren) as one dossier, 10 to 30 real documents, fetched by hand; the report records who checked `robots.txt` and the terms, and when |
| ranking gate | at least 5 questions, each with its expected document, written **before** any result is seen; pass when the expected document is in the top 8 for at least 4 of 5 — gates this pilot run only |
| PII gate | a person reads the full `/anonymized` text of every pilot document against the source; any residual direct identifier of a private person (BSN, IBAN, e-mail, phone, name, home address) fails the pilot, unless that document is excluded with the reason written down |
| also reported, not gates | residual count, placeholder count, the ORGANIZATION over-anonymisation rate; officials' names without a public role, as a separate finding |
| a layer that did not run | counts as failed, e.g. a NER backend that is down |

**Gold set.** Offsets and hash only (`sha256, start, end, type`), no PII text
in git — this works only because a published source can be rebuilt from the
public PDF. Do not generalise the rule: unpublished documents need their own
data-handling decision.

**No recall claim from published material.** Published Woo material has
already been anonymised by the municipality before wordsworth ever sees it. A
pilot on it can show residual identifiers and over-anonymisation, but it cannot
show what wordsworth would have missed had it been the one anonymising from
the unanonymised original — there is no unanonymised original in this pilot to
miss anything against. **The pilot report does not use the word "recall" for
PII**, and anonymisation of *unpublished* documents remains unproven by this
pilot.

Provenance for the pilot corpus is recorded at ingest via `source_url` and
`fetched_at` (see `docs/reference/ingest.md`), not read back out of an eval
script's `herkomst.jsonl` after the fact.

**Gate order: check, then manifest, then ingest.** `wordsworth-ingest
--manifest` (`docs/reference/ingest.md`) refuses a manifest unless
`check.json` — a JSON object next to `manifest.jsonl`, with `checked_by`,
`checked_at`, `robots_txt_url`, `robots_txt`, `paths_used`,
`paths_disallowed_used`, `terms`, `anubis`, `user_agent`, `delay_seconds` and
`decision` — passes: every field present, `paths_disallowed_used` empty, and
`decision` `"proceed"`. The check is filled in by the person who ran the
fetch, before the manifest is ever handed to ingest — "a template that can be
filled in afterwards proves nothing." Only once that gate passes does the
manifest's per-file sha256/unlisted-file checks run, and only then is
anything ingested. A `stop` decision stops the pilot there; falling back to
another source (e.g. Gelderland) is a separate decision, not something ingest
does on its own.

Within the run itself, the layer rule holds: a document that does not reach
`indexed` because a layer did not run — OpenAnonymiser down included — is
reported as failed, never as a success with a note, and the run exits
non-zero.

`scripts/eval/woo_passage_eval.py herkomst.jsonl CACHE.json` measures candidate
2 (passage embeddings, `wordsworth.eval.passages`: 200-word windows every 150
words, a document scored by its best passage). Passages exist only for the Woo
documents, so it measures **every** configuration inside that one pool --
BM25 filtered to the pool's ids, kNN exact in-process -- and its absolute
numbers are not comparable with the full-index ones above; the comparison
between configurations is. The passage vectors are cached, so a dropped run
resumes.

## Contextual passages and rerank (offline)

Change `contextual-passages-and-rerank` measures Anthropic's contextual
retrieval steps on the same derived Woo collection, offline and with local
models only:

```bash
# the model work, cached and resumable (hours on CPU)
python scripts/eval/woo_context_eval.py prepare herkomst.jsonl TEXTS CACHE \
    --ollama-url http://127.0.0.1:11434 --threads 2
# the scores; add --rerank-url for the cross-encoder
python scripts/eval/woo_context_eval.py score herkomst.jsonl TEXTS CACHE
```

`TEXTS` holds one `<file name>.txt` per document, the text of the published
PDF as `pdf_text.positioned_text` extracts it. It reads text files and local
models and writes only `CACHE`: never the production database or index.

**Not comparable with the full-index numbers above.** The pool is the 194 Woo
documents with text and nothing else, so every configuration scores higher
than on the production index; BM25 alone is measured in the same run and is
the reference. The text is the published text, not the de-identified text,
and BM25 runs in process (`lexical.py`) without the Dutch stemmer.

Per configuration and length third it reports `recall@8` (documents by their
best passage), `passage@8` (a passage of the relevant document is among the 8
the model reads), `stage1` (the first stage held it at all), `words` (size of
the sources) and `docs` (how many documents the 8 passages come from), plus
the cost of every model call and the share of context words that do not occur
in the document. Results: `openspec/changes/contextual-passages-and-rerank/tasks.md`,
section 4.

Outcome, 2026-12-26 (agent host, 194 documents; passage configurations judged
on `passage@8`, what reaches the model; full table in tasks.md 4.1):

| configuration | short | middle | long |
|---|---|---|---|
| BM25 alone, recall@8 (reference) | 0.731 | 0.933 | 0.882 |
| production (RRF, document kNN), recall@8 | 0.731 | 0.933 | 0.824 |
| passages, no context, passage@8 | 0.731 | 0.833 | 0.824 |
| passages, extractive summary as context, passage@8 | 0.808 | 0.833 | 0.853 |
| passages, LLM context in BM25, passage@8 | 0.731 | 0.833 | 0.824 |
| passages, LLM context in BM25 and kNN, passage@8 | 0.731 | 0.833 | 0.853 |
| passages, rerank 10 candidates x 40 words, passage@8 | 0.731 | 0.833 | 0.794 |

No configuration reaches BM25's middle and long thirds: the 20 documents of
stage 1 hold the right one for 0.933 / 0.912 at most, and the passage stage
loses some of those. The LLM context adds nothing that holds over the bare
passages (in both halves: +0.03 in the long third at k = 8, worse at k = 5),
and six of ten hand-read contexts state something their document does not
support. The extractive summary as context (no model) is the best variant. The
affordable reranker (14 s median) does not help. In this pool the production
ranking is almost as good as BM25, so the harness does not reproduce the
October gap on the full index.

What the passage sources do change is what reaches the model. Ollama cuts a
prompt past its window by keeping the end, so with whole documents the
instructions and the best-ranked sources go first (checked on Ollama 0.32 on
the agent host; wordsworth #653). Estimated with `window@8` (a source counts
when its `[id]` line survives 4,096 tokens less the answer and the question):
at `/ask`'s default k = 5 the right document reaches the model for 78% of the
known items with passages (about 900 words) and 13% with whole documents
(about 3,700 words). At k = 8 neither fits: 26% and 3%.
