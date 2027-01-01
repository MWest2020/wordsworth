---
status: current
last_reviewed: 2027-01-01
---

# Limits and evaluation

What Wordsworth has been measured on, the numbers, and what has not been
tested. Each number links to the run it comes from. Read it before relying on
Wordsworth for documents nobody has anonymised before.

## In one paragraph

Wordsworth has processed **one real Woo dossier end to end**: the Woo
publication of Gooise Meren from 2022, 415 live documents. Detection quality
has been measured on material from **two publishers** (that municipality and
the province of Gelderland), and all of it had **already been anonymised by
the publisher** before Wordsworth saw it. So we know what Wordsworth finds in
what a publisher left in; we do not know what it would miss in a document
nobody has touched. Everything else (other municipalities, other document
types, unpublished files, other formats) is untested.

## What it has run on

| Material | Publisher | Size | What it was used for | Source |
|---|---|---|---|---|
| Gooise Meren Woo-publicatie 2022 | municipality | 415 live documents, 2,821 pages, 408 indexed | the pilot: the whole pipeline, the console, search, anonymised PDFs, a PII read of a sample, a ranking gate | [pilot report](pilot-report-gooise-meren-2022.md) |
| 200 Woo documents from `open.gelderland.nl` | province | 200 PDFs, 15 of them scans | the pipeline on real files, a check of the index for leftover identifiers, a derived ranking collection | [meting 01](meting-woo-corpus-01.md), [evaluation](../reference/evaluation.md#ranking-on-the-real-woo-corpus-derived-collection) |
| 29 excerpts of Gelderland Woo PDFs, with gold | province | 29 excerpts of about 2,800 characters from 20 decisions, 507 labelled spans | precision and recall of detection per type and layer | [meting 09](meting-pii-woo-09.md), [annotation guidelines](../reference/pii-gold-woo.md) |
| Synthetic documents | none (generated) | 500 letters; 10 sentences; a long-document corpus | the machinery: detectors, metrics, over-detection, long-document ranking | [evaluation](../reference/evaluation.md), [meting 07](meting-overdetectie-07.md), [08](meting-overdetectie-08.md), [synthetic long corpus](../reference/synthetic-long-corpus.md) |

No text of any of these documents is in this repository: gold sets hold
offsets and hashes only, rebuilt from the public PDFs.

## Detection

From [meting 09](meting-pii-woo-09.md), run on 3 December 2026 with all layers
and the detection lists, corrected for the model service's offset shift (#605).
Span level: a detection counts only with the exact start, end and type.
Precision here is with the lists: the true positives of the corrected run over
those plus the false positives left after the lists (the lists cost no recall).

| Type | Gold spans | Precision | Recall | Note |
|---|---|---|---|---|
| PERSON | 11 | 0.05 | 1.00 | all 11 are officials acting in function; 95% interval for recall 0.74–1.00; 192 false positives after the lists, mostly role words (`ambtenaren`, `uw cliënte`) |
| EMAIL | 36 | 0.58 | 1.00 | |
| PHONE_NUMBER | 27 | 0.56 | 0.74 | found by the model only; no phone rule yet |
| DATE_TIME | 121 | 0.79 | 0.83 | a date on its own is rarely personal data |
| POSTCODE | 30 | 1.00 | 0.53 | all 14 misses are after `Postbus`, which is the intended exception: 15 of 15 postcodes that are not a PO box found |
| IBAN | 6 | 0.67 | 0.33 | the rules alone found 1 of 6 (four broken by OCR, one written with spaces); the model found one more |
| ORGANIZATION | 144 | 0.27 | 0.64 | |
| LOCATION | 93 | 0.19 | 0.40 | |
| ADDRESS | 39 | — | 0.00 | no layer produces ADDRESS; streets are caught by a deny-list pattern and postcodes by the rules, counted as other types |
| BSN | 0 | — | — | **not measured on real text**: no BSN in the set |
| All | 507 | 0.32 | 0.62 | token-level recall 0.75 |

**Leaks after the lists** (a labelled span with no overlapping detection):
PERSON 0, EMAIL 0; PHONE_NUMBER 6 (all general numbers of the province or a
municipality), IBAN 3 (the province's own account, broken by OCR), ADDRESS 18
and POSTCODE 14 (mostly PO boxes and the provincial office).

Two independent annotators agreed on 128 of 135 spans (exact F1 0.948) before
arbitration; no disagreement was about whether something was personal data.

On the 200 Gelderland documents ([meting 01](meting-woo-corpus-01.md)): all
203 ended `indexed`, none failed, in 2 h 02 min; the index held no e-mail
address, no valid IBAN and no mobile number afterwards. That run also found 123
full addresses whose street, number and postcode had survived; a postcode
rule and a street pattern were added after it.

On the pilot dossier: a read of 15 anonymised documents found one leftover full
name (a name with `ter`) in one document
([pilot report](pilot-report-gooise-meren-2022.md#4-the-pii-gate-slot)). The
particle-name layer and a reprocess followed; a count over the 415 live
documents on 22 December found 0 gazetteer first names with a particle and a
surname in clear ([roadmap](../reference/roadmap.yml)).

**Over-detection is the larger problem.** Ordinary words are taken for names,
places and organisations: 9 to 98 codes per 100 words in the pilot sample, and
a PERSON precision of 0.05 in meting 09, with the lists. It makes the text harder to read and
the replaced words unsearchable. Places and government bodies are no longer
replaced since 28 December 2026; meting 09 ran before that and has not been
repeated.

## Anonymised PDFs

On the pilot dossier, 31 December 2026 and 1 January 2027:

- **406 of 408** indexed documents have a current box map; **404** serve an
  anonymised PDF. The other 4 answer `409`: 2 have no box map (a value could
  not be located, and a document whose values cannot all be located gets no
  PDF at all), 2 have a box without surface
  ([roadmap](../reference/roadmap.yml)).
- **0 of 408** documents show text that was replaced
  (`openspec/changes/archive/2026-12-31-box-every-spelling/design.md`).
- Recomputing every box map with the current code: **409 of 409** the same
  boxes, 0 newly refused
  (`openspec/changes/archive/2027-01-01-box-map-safety/tasks.md`).

## Search and ranking

- **Pilot ranking gate: 5 of 5** expected documents in the top 8 (the gate asks
  4 of 5). The questions were written by the coding session from the documents
  themselves, under Mark's delegation: a known-item test, easier than a key
  user's own unseen question ([pilot report](pilot-report-gooise-meren-2022.md#3-the-ranking-gate-slot)).
- **Derived collection on the 200 Gelderland documents** (116 known-item
  queries built from file names; title words favour BM25). Recall@8 by length
  of the document, short / middle / long:
  - production ranking (RRF over BM25 and whole-document vectors), 5 October
    2026: 0.731 / 0.355 / 0.400;
  - BM25 alone, 3 October 2026: 0.615 / 0.793 / 0.686.

  **Long and middle-length documents are found less well than by BM25
  alone.** In a smaller offline pool (194 documents, 26 December 2026) the gap
  nearly closes (0.731 / 0.933 / 0.824 against BM25's 0.731 / 0.933 / 0.882),
  but that pool is not the production index
  ([evaluation](../reference/evaluation.md#contextual-passages-and-rerank-offline)).
- **`/ask`**: at the default of 5 passages, the right document reaches the
  model for 78% of the known items; whole documents would get there for 13%.
  The quality of the answers themselves has not been judged.
- No relevance judged by people; no questions from real users.

## What is not tested

| Not tested | Why it matters |
|---|---|
| Documents that were never anonymised by a person | recall on what a publisher removes is unknown; on 7 December 2026 it was decided not to collect such documents |
| Other municipalities, ministries, water boards, other templates | all numbers come from two publishers; 16 of the 29 gold excerpts share one letter template |
| BSNs in real text | none in the gold set |
| Formats other than PDF | they are not accepted |
| Languages other than Dutch | the model is multilingual; the rules, lists and gold are Dutch |
| More than about 750 documents in one installation | the largest corpus so far |
| Throughput under load | measured once: 200 documents in 2 h 02 min; a reprocess of 770 documents took 14 hours (September 2026) |
| The key service in the live path | built and deployed, not yet switched on |
| The irreversible mode on the pilot dossier | the pilot ran reversibly |
| An independent security review | none has been done |

## What comes next

Three to five more public Woo dossiers from different kinds of public bodies,
each measured the same way: the plan, with sources and cost, is in
[roadmap: backbone and UI](roadmap-backbone-and-ui.md#7-more-evaluation).
