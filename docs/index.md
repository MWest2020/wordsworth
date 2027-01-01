---
status: draft
last_reviewed: 2027-01-01
---

# wordsworth docs

wordsworth is a sovereign pipeline that turns large volumes of (mostly Dutch)
government documents into a searchable, privacy-safe corpus. This `docs/` tree
follows the handbook docs contract; the project overview lives in the
[README](../README.md), which this page points to rather than replaces.

**Status:** proof-of-concept, under construction. Design and delta specs live
under `openspec/`.

## Wording

The word "lakken" (or "gelakt") is never used: wordsworth anonymises, by
default through OpenAnonymiser/Presidio. In Dutch write "anonimiseren" /
"geanonimiseerd"; in English "anonymise" / "anonymised", not "redacted".
Paths, routes and code identifiers such as `redacted.pdf` are API contracts
and keep their names.

## Start here

- [How Wordsworth works](explanation/how-wordsworth-works.md): the pipeline end
  to end, with a diagram: ingest, detection, pseudonymisation and keys, the
  index, search, reveal, the audit chain, the anonymised PDF.
- [API reference](reference/api.md): every endpoint by task, who may call it,
  an example request and response on synthetic data.
- How-tos: [anonymise a document](how-to/anonymise-a-document.md),
  [pseudonymise and reveal](how-to/pseudonymise-and-reveal.md),
  [search and rank](how-to/search-and-rank.md),
  [export keys](how-to/export-keys.md) (not built yet).
- [Limits and evaluation](explanation/limits-and-evaluation.md): what has been
  measured, on what, and what has not been tested.
- [Roadmap: backbone and UI](explanation/roadmap-backbone-and-ui.md): the plan
  for an API backbone, a web UI, any file type, key export and more
  evaluation, with dates.

## Sections

- [reference/](reference/architecture.md) — facts: pipeline architecture,
  invariants, stack, and configuration.
  - [evaluation](reference/evaluation.md) — the IR evaluation run: CLI,
    id-matching precondition (`object_key` = qrels doc ids), runtime needs.
  - [synthetic-long-corpus](reference/synthetic-long-corpus.md) — the long
    synthetic PDF corpus generator: page-level gold, scanned pages, the
    long-document ranking query.
  - [cli](reference/cli.md) — the `wordsworth` API client: install, commands,
    ingesting a directory.
  - [originals-ingest-seam](reference/originals-ingest-seam.md) —
    `read_original`/`write_original`, the only way code reads or writes an
    original, and `transit_factory`'s one client per KEK name.
  - [originals-readers](reference/originals-readers.md) — the five readers
    of an original moved onto `read_original`: what each reads, the 503
    `key service unavailable` mapping on the two PDF routes, and the reads
    that stay plain.
  - [lock-order](reference/lock-order.md) — the one order every document
    writer takes its locks in (rows, key rows, audit chain, mappings), what
    follows from it, and the known exceptions.
- [explanation/](explanation/nora-gap-analysis.md) — reasoning and decisions.
  - [Key-user review 2026-10-28](explanation/review-key-user-2026-10-28.md) — the
    console against four jobs: find topics, ask, judge relevance, share.
  - [Why a result matched](explanation/why-a-result-matched.md) — the passage
    closest to the question against the passage that ranked the document; why
    nothing is stored; the limits.
  - [Lessons: contextual retrieval](explanation/lessons-contextual-retrieval.md) —
    what Anthropic's recipe did on a local CPU (contexts wrong, reranker slow),
    the silent prompt truncation it uncovered, and "measure what reaches the model".
  - [NORA gap analysis](explanation/nora-gap-analysis.md) — wordsworth tested
    against the "Anonimiseren & Pseudonimiseren bij de Bron" target architecture;
    verdict per requirement, build order.
  - [ADR-0005](explanation/adr/0005-nora-target-architecture-alignment.md) —
    what wordsworth adopts, adapts and declines from that architecture.
  - [ADR-0007](explanation/adr/0007-one-token-per-type.md) — one token per type,
    also where a combination identifies: why a named quasi-identifier is
    reported and measured but never fused.
  - [ADR-0008](explanation/adr/0008-envelope-encryption-of-originals.md) —
    originals encrypted under a key per document, wrapped by a KEK that can be
    the organisation's own; crypto-shredding on delete.
  - [ADR-0009](explanation/adr/0009-separate-key-and-reveal-service.md) — one
    service holds the keys, the encrypted values and the reveal decision; the
    rest of wordsworth sees tokens only.
  - [meting 02](explanation/meting-combinaties-02.md) — 654 of 751 documents
    carry PERSON + DATE_TIME + LOCATION together, and what that number does and
    does not say.
  - [meting 09](explanation/meting-pii-woo-09.md) — precision and recall on
    29 published Woo excerpts with gold (offsets only in git), per type and
    layer; the [annotation guidelines](reference/pii-gold-woo.md) behind it.
    [Meting 07](explanation/meting-overdetectie-07.md) and
    [08](explanation/meting-overdetectie-08.md) are the same run on the
    synthetic fixture.
  - [shared anonymisation base](explanation/shared-anonymisation.md) — design
    note (Dutch, draft): what Wordsworth and Lantri each detect today, where
    they drift, options for one shared base (`nl-pii-core`), the recommended
    route with a shared regression set, and open questions for Mark.
  - [pilot report template](explanation/pilot-report-template.md) — the
    published-dossier pilot's report, with two gate slots only Mark fills.
  - [access identity](how-to/access-identity.md) — logging in as a person, and
    why the readable header is never a source.
  - [index mapping](how-to/index-mapping.md) — adding a field to the search
    index, and why a missing one fails silently rather than loudly.
  - [detection lists](how-to/detection-lists.md) — allow/deny JSON lists,
    `lists_hash` in audit, the feedback endpoint.
  - [dataset pseudonymisation](how-to/dataset-pseudonymisation.md) — CSV
    column path: profiles, per-attribute/per-record, NEN 7524-style output.
  - [pdf-redaction](how-to/pdf-redaction.md) — the anonymised/reveal PDF
    endpoints, the `stale`/`value-not-located` responses, how it is built.
  - [`/ask` over passages](how-to/ask-passages-and-rerank.md) — passage
    sources, a local reranker and whole small dossiers; all off by default.
  - [local demo](how-to/local-demo.md) — one command serves the console on
    synthetic data with in-process stand-ins; proves pages, not detection or ranking.
  - [film](how-to/film.md) — the proof-gated explainer film: a claim is in it only
    when its check passes today; numbers come from check output.
