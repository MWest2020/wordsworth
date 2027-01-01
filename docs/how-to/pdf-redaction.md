---
status: draft
last_reviewed: 2027-01-01
---

# Runbook: the anonymised PDF

`GET /documents/{id}/redacted.pdf` and `POST /documents/{id}/reveal.pdf`
return the document as a PDF with layout, images and pages intact, but with
every detected value removed from the page — not just covered — and a typed
label (`[PERSOON 1]`) painted on its box. ADR-0005 D11 is amended narrowly for
this: an anonymised rendering of the source PDF is a core output; other formats
(docx and the like) stay out.

`redacted.pdf` is open to a caller on the corpus-read list, and also to the
recipient of a grant that is active, unexpired and scoped to this document —
a PPL-0 grant included (`document-read`, see [api-auth](api-auth.md#effect)).
`reveal.pdf` is decided by the grant presented, as before.

## Preconditions

Only in **reversible mode** (`WORDSWORTH_REVERSIBLE=true`, a key provider and
mapping store configured): the box map is built by transiently decrypting the
document's own pseudonyms to locate them in the PDF, so a document anonymised
with the irreversible driver — which keeps no mapping — has nothing to locate
and never gets a box map. `GET .../redacted.pdf` then answers 409.

## Get the anonymised PDF

```sh
curl $API/documents/<doc>/redacted.pdf -o redacted.pdf
```

Cached under `redacted/<doc>/<render_version>/<boxmap_hash>` in object
storage — a second call reads the cached object rather than re-rendering.
`render_version` is a constant in `pdf_render.py`, bumped by hand with every
change to that module, so a renderer change (a size fix, a box fix) is never
served from a render an older renderer made — the new version simply misses
the cache and renders again. Objects under the old
`redacted/<doc>/<boxmap_hash>` prefix (from before this change) and under a
superseded `render_version` are never read again; they only cost storage, not
correctness. Clear them by hand when reclaiming space — nothing reads them.
Responses:

| Status | Meaning |
|---|---|
| 200 | the anonymised PDF |
| 404 | unknown document |
| 410 `"document deleted"` | the document is deleted — checked before the cache; the deletion removed its renders and box map ([deleting documents](deleting-documents.md#the-anonymised-pdf-of-a-deleted-document)) |
| 409 `"no box map yet..."` | not processed in reversible mode, or the last run hit `value-not-located` |
| 409 `"stale"` | the current detection lists differ from the ones the box map was made under |
| 409 `"document is superseded by ..."` | a retired copy; fetch the survivor named in the message (same as `reveal.pdf`) |

A `stale` response means the lists moved (git change, redeploy) since this
document's box map was built — not necessarily that the document itself is
behind. `reanonymize` (see [reversible backfill](reversible-backfill.md) and
[detection lists](detection-lists.md)) rebuilds the box map under the current
lists; the next call then serves a fresh PDF.

## Reveal a granted type, as a PDF

```sh
curl -XPOST $API/documents/<doc>/reveal.pdf -H 'content-type: application/json' \
  -d '{"grant_id":"<grant_id>","types":["PERSON"]}' -o reveal.pdf
```

The same grant and the same gates as [`/reveal`](grants.md) — a document that
has no box map yet also answers 409 here; a deleted one answers 410, but only
to a caller the grant covers (reveal-authorize-first, #487) — anyone else gets
the uniform refusal (see [grants: a refusal says nothing](grants.md#a-refusal-says-nothing)),
never 410. The granted type is drawn in clear,
straight from the original page (nothing is decrypted to render it: the box
for that type is simply left unpainted, so the original pixels and the
original invisible text pass through); every other type keeps its box and
label. The result is **never cached or stored** — a cached reveal would be a
store of clear PII — and is audited exactly like `/reveal`: a `deanonymize`
record with `view: "pdf"`, the resolved types, and no clear value.

## The `value-not-located` audit record

Detection, profiling, the index text and the box map all read the **one** PDF
extraction (`positioned_text`, pypdfium2, `text_source` `pdfium-v1`,
pdf-redaction-locate) — pypdf is not used to extract PDF text any more. A
space is inserted where pdfium itself emits none between two characters that
sit far enough apart on a line; the inserted space has no character box, so
nothing is drawn for it.

A value is located **whole-word** in that positioned text, in every form its
token stands for (`locate_patterns.py`, box-every-spelling). The store keeps
the first spelling of a token, from whichever document came first, so the page
can have another one. Matching follows the type's normalisation rule:

- casefold types (PERSON, ORGANIZATION, LOCATION, EMAIL): any case;
- POSTCODE: any case and any whitespace;
- BSN: any dots, dashes or whitespace between the digits, with or without the
  zeros that pad it to nine (`1234.56.782`, `1234 56 782`);
- a date: every numeric format that normalises to the same day (`5-6-2022`,
  `05/06/2022`, `2022-06-05`, `20220605`);
- every other type: exact. An accent matches composed or decomposed.

One case is refused instead of matched: a character that becomes two when case
is ignored, such as `ß` and `ss`, or the ligature `ﬁ` and `fi`. Both spellings
are one token, but no pattern finds the one from the other. A document is
refused (0 located) when a stored value has such a character, or when the page
spells a stored value with one. Elsewhere on the page it does no harm.

Line breaks and page breaks act as a word separator, and a value's words match
with optional whitespace between them. So a value over two lines or two pages
is found, with a box on each. Every match is painted, also one the detector did
not replace, such as the same date in another format.

A value can have another token inside it, when an entity was detected around
one the deterministic layer had already placed. That part gets its own box
under its own token (its label is the token itself), so a reveal of the outer
type does not show it.

The count check: a token's count in the anonymised text must be at most the
whole-word match count of its value in the positioned text. When it is not,
or when the token's mapping or key is gone (0 located),
the run writes a `value-not-located` audit record (the PII type and the two
counts, never the value) and persists no box map — a partly-anonymised PDF is
never produced. It also removes the box map of an earlier run, in the same
transaction (box-map-safety, #668): that map does not cover what this run found.
A PDF cached from it stays in the object store until the document is deleted,
but without the map it is not served. The endpoint then answers 409 until a later run (after a
text/lists change) locates it. `POST /reprocess` (see
[reversible backfill](reversible-backfill.md)) lists every `value-not-located`
outcome it hits in its `problems` response, by document, PII type and the
counts (`located of in-text`, e.g. `0 of 1 located`).

## The count-by-type report

`wordsworth.value_not_located_report.by_type(problems)` groups a reprocess
run's `value-not-located` outcomes (its `problems` dict) by PII type: per
type, the number of documents and the located/occurrence totals summed across
them — nothing else. It is a pure function over the `problems` dict the
reprocess endpoint already returns, so it runs offline on synthetic input and,
unchanged, over the real response of a live run (see
[reversible backfill](reversible-backfill.md)). It never carries a value, a
page text or a context window — only the PII type and integers.

## When replacement itself survives: `AnonymizationInvariantError`

A `value-not-located` miss means a value could not be found again in the PDF
to box it — the text itself is clean. A detected value that is still present
in the anonymised *text* after replacement is a different, more serious
failure: the pseudonymiser refuses to emit it and raises
`AnonymizationInvariantError` with code `waarde-overleefde-vervanging`
(`pseudonymizer.py`). It carries only safe features of the survivor — `label`,
`lengte`, `in_bron`, `na_vervanging`, `woorden`, `alnum` — never the value
itself, in the error, its `str`/`repr`, or the audit record. It is not
retried: `is_transient()` (`retry.py`) returns `False` for it, so a document
raising it counts as `failed`, never `retryable` — retrying a deterministic
code bug only burns GLiNER time to reach the same conclusion again.

## Character boxes: tight, or loose when tight is empty

Every box comes from `pdf_text.char_box`: pdfium's tight character box, or
its loose box (the font's full bounds) when the tight one is degenerate.
The Word-exported PDFs of the Gooise Meren Woo dossier report a tight box
0.01 pt high for every character (2026-10-26). Box maps built from those
covered nothing, and the first "anonymised" PDFs showed every name; those
cached renders were deleted by hand the same day — bumping `render_version`
now makes that unnecessary, since the fix itself changes the cache key.

The render refuses a box with no surface (`DegenerateBoxError`); the two
PDF endpoints answer 409 `"box map unusable ..."` until `reanonymize`
rebuilds the box map with real boxes. A few documents have glyphs that pdfium
gives no usable height at all, tight or loose; they keep answering 409. An anonymised PDF that hides nothing is
never served.

## How it is built

Every page is rasterised at 300 dpi; the rectangles are painted into the
raster, so the text underneath is genuinely gone, not covered. The painted
raster is then JPEG-encoded (quality 80) before the PDF is rebuilt from
scratch with reportlab — flate, reportlab's default, barely shrinks a 300 dpi
page raster and one document came out at 151 MB under it; JPEG keeps a page
under the 1 MB/page budget `tests/test_pdf_render.py::test_page_size_is_bounded`
enforces. Encoding happens after the boxes are painted, so the codec never
sees anything but the box colour under an anonymisation box. The PDF then carries
vector `[PERSOON 1]`-style labels on the boxes (`legible.to_legible`'s
numbering — the same as `?view=legible` on `/documents/{id}/anonymized`) plus
an invisible text layer for everything that is *not* anonymised, so search and
copy keep working for the rest of the page. Nothing is copied from the source
document: no metadata, no annotations, no outline.

### One PDF at a time per process

pdfium is not thread-safe, not even for two different documents: on
2026-12-31 two PDF requests at once made an API worker die with SIGSEGV
(#671). Every call into pdfium now runs under one lock per process
(`pdfium_lock.py`, change `one-pdf-at-a-time`). That covers profiling, text
extraction, the box map, the render, and ocrmypdf's rasterising in OCR
recovery.

In use this means that a second PDF request on the same worker waits its turn
instead of running alongside. Text extraction and the box map keep the lock for
one document, a render for one step on one page. Each gunicorn worker has its
own pdfium and its own lock, so two workers still render at the same time.

New code that reads a PDF uses `locked_pdf` and never imports pypdfium2 itself;
`tests/test_pdfium_lock.py` fails otherwise. `python tests/pdfium_hammer.py
--no-lock` shows the crash.

### The label on a box

The label is white Helvetica on the black box (`pdf_labels.py`), sized to the
box: 80% of the box height, at most 10 pt, and smaller when the label would
otherwise be wider than the box (`[POSTCODE 1]` over `6601 AB`). It does not
go under 4 pt; a label that still does not fit, as over a pair of initials, is
clipped to its box, so no white text runs out over the page. The full label is
in the text layer either way, so search and copy find it.

Until render version 2 the labels were in the file but could not be seen
(#448). The invisible text layer is drawn first, in PDF text render mode 3,
and that mode is graphics state: it stayed on for the labels drawn after it.
Search found `[PERSOON 1]`, the eye found a black box. The layer now ends by
setting the mode back, and `tests/test_pdf_labels.py` looks at the pixels of
each box at 96 dpi (a browser's 100%) rather than at the text layer, which is
the check that would have caught it. `RENDER_VERSION` is part of the cache key
of an anonymised PDF, so renders cached under version 1 are not served again: the
first request after the upgrade renders anew.

Scanned documents use the existing OCR text layer
(`object_key` repointed by the OCR recovery step) — there is no separate OCR
path for anonymisation.

## In the console

The console document page (`/console/documents/{id}`) links both views
(change `console-pdf-views`); it embeds no viewer, the browser opens the PDF.

- **Geanonimiseerde PDF** links `GET /documents/{id}/redacted.pdf` when the document
  has a box map made under the current detection lists. Otherwise the page
  says why not: no box map yet, or a stale one. The page and the route make
  that check in one function, `pdf_redaction.box_map_status`, so they cannot
  disagree.
- **Onthul als PDF**, on every active grant row, posts
  `{"grant_id": ..., "types": [the checked types]}` to
  `POST /documents/{id}/reveal.pdf` (`static/console_pdf.js`) and opens the
  returned PDF from an in-memory blob. The browser may block that window after
  the render; the "Open de onthulde PDF" link in the status line always works.
  The button is disabled, with the reason next to it, when there is no box map
  or the box map is stale (`reveal.pdf` itself does not yet refuse a stale box
  map: #438).
- **Without an object store** the two PDF routes are not mounted (`serve` can
  run without one). The page then says "PDF's zijn op deze installatie niet
  beschikbaar" and shows no reveal-PDF button.

Some refusals only a render can find, so the link or button is there and the
route refuses: a box map from before the char-box fix (409 `box map unusable`,
see above) and an unreachable key service for the encrypted original
(503 `key service unavailable`). The page shows the route's answer: "Geweigerd"
for 401/403, "Niet gelukt" for anything else.

Both requests go to the API routes above with the console cookie: the
anonymised PDF through `document-read` (the corpus-read list, or a grant in
force on this document), the reveal PDF through the grant's `authorize()` and
its audit record (`view=pdf`). The console adds no authorisation code. The reveal PDF is rendered fresh on every call, answered
with `Cache-Control: no-store`, and never written to the object store.
