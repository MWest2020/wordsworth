---
status: current
last_reviewed: 2026-12-03
---

# PII gold set from published Woo documents

A labelled set for `wordsworth.eval.pii_run` and `overdetection_run`, built
from documents a government body has already published under the Woo. First
used by [meting 09](../explanation/meting-pii-woo-09.md).

## What is in git, and what is not

No document text is committed, not even public text. The repository holds
offsets and hashes only, the rule the pilot gold set already followed
(`evaluation.md`, "Gold set"): a published source can always be rebuilt from
the public PDF, so the text never needs to travel through git.

| file | holds |
| --- | --- |
| `docs/explanation/meting-pii-woo-09.herkomst.jsonl` | per PDF: source URL, decision page, fetch time, bytes, sha256 of the PDF, public status |
| `docs/explanation/meting-pii-woo-09.gold.jsonl` | per excerpt: `id`, `file`, `start`/`end` of the excerpt in the extracted text, `sha256` of the excerpt, and `entities` (`start`, `end`, `type`, relative to the excerpt) |

## Rebuilding the gold file

```bash
uv run python scripts/eval/rebuild_woo_gold.py \
    docs/explanation/meting-pii-woo-09.gold.jsonl \
    docs/explanation/meting-pii-woo-09.herkomst.jsonl \
    /tmp/woo-gold.jsonl --cache /tmp/woo-pdf
```

It downloads each PDF (identifying itself, one second between requests),
refuses a PDF whose sha256 differs from provenance, extracts text with the
pipeline's own extractor (`wordsworth.extraction.extract_text`, so the text is
the text detection sees), cuts the excerpt and refuses it when its sha256
differs. The output is the ordinary gold format (`id`, `text`, `entities`),
which `pii_run` and `overdetection_run` read as they are. A changed PDF or a
changed extractor is a hard error, never a silently shifted span.

Write the output outside the repository. It holds document text.

## Annotation guidelines

The gold records **which entities are in the text**, by type. It is not a
anonymisation policy: an organisation name or a date is gold even though nobody
would anonymise it. That keeps one file usable for both questions: recall on the
types that are personal data, and overdetection (a detection where the gold
has nothing, or a different type).

Label the text as extracted, OCR errors included, while a reader would still
recognise the entity (`post@ gelderland.nl` is an e-mail address). Do not
label fragments that no longer carry it (`@gelderland.nl]`, a truncated
`026-`). Spans do not overlap and have one type. Leave out surrounding
punctuation, titles (`de heer`, `mevrouw`) and roles.

- **PERSON**: names of natural persons, full or partial: a first name alone, a
  surname alone, `Drenth, Peter` as one span.
- **ORGANIZATION**: named organisations: companies, foundations,
  associations, banks, media, government bodies (`Gedeputeerde Staten`, `GS`,
  `college van burgemeester en wethouders`, `BIJ12`), abbreviations that name one (`ODRN`, `NVWA`), and named
  committees (`Commissie rechtsbescherming`). `gemeente` or `provincie` directly
  before the place name belongs to the span (`provincie Gelderland`,
  `gemeente Renkum`, also across a line break). Not: internal units, teams or
  desks (`Provincieloket`, `Woo-team`, `afdeling ...`), software, platforms and
  products (`DocBase`, `Outlook`, `DigiD`, `Facebook` in "volg ons op
  Facebook"), laws (`Woo`), event or project names, a bare
  `provincie` or `gemeente`.
- **LOCATION**: places, municipalities, regions, countries, natural areas and
  parks (`Veluwe`, `Nationaal Park Hoge Veluwe`), named facilities and
  landmarks (`Kasteel de Schaffelaar`), and a street name without a house
  number. A place inside an ORGANIZATION span is not labelled again.
- **ADDRESS**: street plus house number (`Markt 11`), and `Postbus 9090`.
  Postcode and city are separate spans.
- **POSTCODE**: `1234 AB` or `1234AB`, also on a Postbus line.
- **DATE_TIME**: calendar dates, month plus year, a year that stands for a
  time (`in 2020`, `periode 2019 tot`), a range written as one expression
  (`2 t/m 6 juli`, `2026-2036`), clock times (`08.30` and `16.30` as two spans,
  without `uur`), and mail-header timestamps as one span with weekday and
  time. Not: years inside identifiers, case numbers or titles
  (`Vervoerplan 2026`, `Wegenverkeerswet 1994`), durations, a weekday without
  a date, relative words (`gisteren`).
- **EMAIL**: the full address. Not a bare domain or URL.
- **PHONE_NUMBER**: complete numbers in any notation, including `14024`.
- **IBAN**: account numbers in IBAN shape, also with spaces or OCR letter and
  digit swaps. Not BIC codes.
- **BSN**: nine-digit citizen service numbers. Not KvK, VAT or case numbers.

Not labelled at all: URLs, KvK and VAT numbers, case and DSO numbers, exemption-ground
codes (`5.1.2e`).

Three rules added after the second pass (meting 09), where the two
annotators differed:

- A capitalised article that is part of the name belongs to the span
  (`De Veluwe`, `De Groene Heuvels`, `De Gelderlander`).
- A weekday directly before a date belongs to the date's span
  (`dinsdag 12 jan 2016`), not only in mail headers.
- Two full dates joined by `tot en met` are two spans; one span only when a
  part cannot stand alone (`2 t/m 6 juli`).

A bare six-digit stamp such as `240111` is not labelled: it may be a date, but
nothing in the text says so.

## Annotation format used while labelling

Spans were not typed by hand. Each excerpt got a list of `TYPE|surface`
lines; a script marks every word-bounded occurrence of the surface (longest
first, never over a span already taken), and `TYPE|surface@@context` limits it
to the occurrence inside a unique context string. A surface that matches
nothing is an error, not a skipped line. A name that runs over a line break
is a different surface (`TYPE|Nico\nBovenweg 44`) and must be listed on its
own: the review of meting 09 found the two misses it had were exactly that. The second annotator used the same
format and the same script, so agreement compares spans, not typing habits.
