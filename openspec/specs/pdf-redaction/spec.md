# pdf-redaction Specification

## Purpose
Created by the change `pdf-redaction`. Mark, via the odin coding session: *"what we want is the anonymising in the

## Requirements

### Requirement: A box map locates values by word, never by offset

The system SHALL compute, inside `process` and `reanonymize`, a box map for a
PDF document: for each redaction the page, the rectangle and the token. The box
map SHALL hold no value and SHALL never be persisted with values. Each detected
value SHALL be located in the pypdfium2 positioned text, never by character
offsets taken from the pypdf text, and whole-word at each edge of the value that
is a word character. A value broken over two lines SHALL give one rectangle per
line, and a value broken over two pages one per page. The positioned text of an OCR'd scan SHALL come from
its existing ocrmypdf `object_key`. A line break in the positioned text SHALL act
as a word separator, so the last word of a line is never joined to the first word
of the next. The words of a value SHALL match with optional whitespace between
them. Matching SHALL follow the normalisation rule of the value's type:
case-insensitive for types whose rule is casefold (PERSON, ORGANIZATION,
LOCATION, EMAIL), case- and whitespace-insensitive for POSTCODE, for a BSN with
any dots, dashes or whitespace between its digits and with or without the zeros
that pad it to nine digits, and for a date every numeric format that the date
rule normalises to the same day. A composed and a
decomposed accent SHALL match each other. Every match SHALL be boxed, including
matches that overlap. A token that stands inside a value SHALL be located by its
own value and boxed under its own token.

#### Scenario: A two-line name gives two rectangles

- **WHEN** a detected name is split over two lines of a page
- **THEN** the box map has two rectangles for it, on that page, with the same
  token

#### Scenario: The box map holds no value

- **WHEN** a box map is persisted
- **THEN** it contains page, rectangle and token only, and none of the detected
  values

#### Scenario: A value at the end of a line is located

- **WHEN** a value is the last word of a line and another word starts the next
  line
- **THEN** the value is located and the box covers only the value

#### Scenario: A value that spans a line break is located

- **WHEN** a detected value contains a line break between two of its words
- **THEN** it is located, with one rectangle per line

#### Scenario: A stored spelling that differs in case is located

- **WHEN** the stored value of a PERSON token differs in case from the page
- **THEN** the page text is located and boxed

#### Scenario: A postcode spaced differently is located

- **WHEN** the stored postcode has no space and the page has one
- **THEN** the page text is located and boxed

#### Scenario: A date in another format is located

- **WHEN** the stored value of a date token is `2022-06-05` and the page has
  `05-06-2022`
- **THEN** the page text is located and boxed

#### Scenario: Two formats of one date on one page

- **WHEN** a page has the same day in two formats
- **THEN** both are boxed

#### Scenario: A value over a page break

- **WHEN** a value starts on the last line of a page and ends on the next page
- **THEN** the box map has a rectangle on each page, with the same token

#### Scenario: A reveal does not show a token inside a value

- **WHEN** a value holds another token and a grant covers only the outer type
- **THEN** the reveal PDF still covers the inner value

#### Scenario: A BSN written with separators is located

- **WHEN** the stored value of a BSN token is `123456782` and the page has both
  `1234.56.782` and `123456782`
- **THEN** both are boxed

#### Scenario: A BSN without its leading zero is located

- **WHEN** the stored value of a BSN token is `012345672` and the page has
  `12345672`
- **THEN** the page text is located and boxed

#### Scenario: A postcode in lower case is located

- **WHEN** the stored postcode is `1234 AB` and the page has `1234ab`
- **THEN** the page text is located and boxed

### Requirement: A value that cannot be located fails hard

For each token, when its count in the anonymised text exceeds the whole-word
matches of its value in the positioned text (`positioned_text`, pypdfium2), the
system SHALL write a `value-not-located` audit record and
`GET /documents/{id}/redacted.pdf` SHALL answer 409 with no PDF. A token in the
anonymised text whose value cannot be read (no mapping, no key, or an unreadable
token inside it) SHALL count as not located. For a type that is compared without
regard to case, a value whose length changes when its case is folded (`ß` and
`ss`) SHALL count as not located, and so SHALL a value that the page also spells
in such a way, whatever the count. A refusal SHALL remove the box map an earlier
run left for the document, in the same transaction as the audit record. There
SHALL be no fallback to a partly redacted PDF.

#### Scenario: A value cannot be found in the positioned text

- **WHEN** a value occurs twice in the pypdf text and once in the positioned text
- **THEN** a `value-not-located` audit record exists and the endpoint answers
  409 without a PDF

#### Scenario: A token occurs more often than its value is located

- **WHEN** a token occurs twice in the anonymised text and its value has one
  whole-word match in the positioned text
- **THEN** a `value-not-located` audit record exists and the endpoint answers 409
  without a PDF

#### Scenario: The mapping of a token is gone

- **WHEN** the anonymised text has a token with no mapping
- **THEN** a `value-not-located` audit record exists, with 0 located, and there is
  no box map

#### Scenario: A refused recompute leaves no map

- **WHEN** a document has a box map and a later run finds a value it cannot
  locate
- **THEN** the document has no box map, and the endpoint answers 409, also when
  the earlier PDF is in the cache

#### Scenario: A refused run that is rolled back changes nothing

- **WHEN** the transaction of a refusing run is rolled back
- **THEN** the earlier box map is still there and there is no
  `value-not-located` record

#### Scenario: The page has the value with ß and with ss

- **WHEN** the stored value is `Strasse`, and the page has `Straße`, which was
  replaced, and `Strasse`, which was not
- **THEN** a `value-not-located` audit record exists, with 0 located, and there
  is no box map

### Requirement: The redacted PDF has nothing under the box

The redacted PDF SHALL be produced by rasterising every page, painting the
rectangles into the raster, and rebuilding the document with reportlab. The
painting SHALL happen before the raster is encoded. It SHALL carry vector labels
(`[PERSOON n]`, from `legible.to_legible`) on the rectangles and an invisible
text layer in which the labels replace the redacted spans. Nothing SHALL be
copied from the source PDF: no metadata, no annotations, no outlines. The page
rasters SHALL be stored compressed, so that the size of the PDF is bounded per
page and not by the raw pixel count.

#### Scenario: Name and BSN are gone from the text layer

- **WHEN** the text of the redacted PDF is extracted with pypdf and with pdfium
- **THEN** neither the known name nor the known BSN occurs

#### Scenario: The box covers the right place

- **WHEN** the redacted page is compared with the source page
- **THEN** every source character box of a redacted value lies inside a
  rectangle, the pixels there are the box colour, and the label is placed on the
  rectangle

#### Scenario: The raster does not show the name

- **WHEN** tesseract is run on the rendered page
- **THEN** it finds no redacted name

#### Scenario: Nothing is carried over

- **WHEN** the output PDF is inspected
- **THEN** it has none of the source metadata, annotations or outlines

#### Scenario: A page costs a bounded number of bytes

- **WHEN** a page with text and a redaction box is rendered
- **THEN** the PDF is smaller, per page, than the budget set in the test, and
  far smaller than the uncompressed raster of that page

#### Scenario: Compression does not weaken the redaction

- **WHEN** the compressed PDF is rendered again and compared with the source
  page
- **THEN** the pixels inside every rectangle are still the box colour and the
  redacted value is not legible in it

### Requirement: The redacted PDF is served from a cache that knows when it is stale

`GET /documents/{document_id}/redacted.pdf` SHALL serve the redacted PDF, cached
under `redacted/<doc>/<render_version>/<boxmap_hash>`. The `render_version` SHALL
be a constant of `pdf_render` that is bumped with every change to `pdf_render`,
so that a change of the renderer never serves a render made by an older one. It
SHALL answer 409 `stale` when the current `lists_hash` differs from the one the
box map was made with. The `reanonymize` operation SHALL regenerate the box map.

#### Scenario: A lists change, then stale, then reanonymize

- **WHEN** the detection lists change, the endpoint is called, `reanonymize` is
  run, and the endpoint is called again
- **THEN** the first call answers 409 `stale` and the last call serves a PDF made
  with the new lists

#### Scenario: A new render version misses the cache

- **WHEN** a redacted PDF is cached under one render version and the render
  version then changes
- **THEN** the next call does not read the old object, renders again, and stores
  the result under the key with the new render version

### Requirement: A grant reveals clear values in the PDF for granted types only

`POST /documents/{document_id}/reveal.pdf` with a grant SHALL draw clear values
for the types the grant allows and keep the label for every other type. The
result SHALL never be cached or stored. The reveal SHALL be audited as a
deanonymize with `view=pdf`, carrying the types and no clear value.

#### Scenario: Only the granted type is drawn

- **WHEN** a reveal PDF is requested with a grant for one type while the
  document also has another type
- **THEN** the PDF shows the clear value of the granted type, the other type
  keeps its label, no object is written under `redacted/`, and the audit record
  has `view=pdf` and no clear value

### Requirement: Reprocess reports every value that could not be located

`POST /reprocess` SHALL list every `value-not-located` outcome in `problems`,
naming the document, the PII type and the counts, never the value. The counts
SHALL read located first, then the number of occurrences in the text (`0 of 1
located` when 1 occurs and none is located).

#### Scenario: Reprocess reports a value-not-located

- **WHEN** a reprocess run hits `value-not-located` for a document
- **THEN** the response `problems` is non-empty and names that document

#### Scenario: The counts are in the right order

- **WHEN** a token occurs once in the text and none is located
- **THEN** the problem reads `0 of 1 located`

### Requirement: The reprocess report counts remaining misses by type

The reprocess report SHALL list the `value-not-located` outcomes grouped by PII
type, with the number of documents and the located-of-occurrences counts per
type. The report, and any module added for it, SHALL log and output only the
type, the length and counts, never a value, a page text or a context around a
value.

#### Scenario: The report is grouped by type

- **WHEN** a reprocess run hits `value-not-located` for documents of several
  PII types
- **THEN** the report names each type with its document count and counts, and
  none of the detected values nor any page text

#### Scenario: A miss still fails closed

- **WHEN** a value cannot be located
- **THEN** no redacted PDF is served for that document and the report lists it

### Requirement: The document page offers the PDF views

The console document page SHALL link the redacted PDF when the document has a
usable box map and SHALL state why not otherwise. For each active grant it SHALL
offer the reveal PDF through the same gates as the API.

#### Scenario: A redacted PDF exists

- **WHEN** an operator opens a document with a box map
- **THEN** the page links the redacted PDF

#### Scenario: No box map yet

- **WHEN** an operator opens a document without a box map
- **THEN** the page says the redacted PDF is not available and why

### Requirement: pdfium is used by one thread at a time

Within one process, every call into pdfium SHALL be made while holding one
process-wide lock, opening and closing a document included. This SHALL cover
profiling, text extraction, the box map, the render and the rasterising that
OCR recovery does through ocrmypdf. The lock SHALL be released on every exit,
also after an error. Every pdfium object SHALL be closed under the lock and not
left to the garbage collector. No database, store or network call SHALL be made
while holding it. A render SHALL release the lock between pages.

#### Scenario: PDF work from several threads at once

- **WHEN** text extraction, profiling, box maps and renders run at the same time
  in threads of one process
- **THEN** the process survives and every result equals the one the same work
  gives alone

#### Scenario: Every path takes the lock

- **WHEN** the calls into the pdfium library are watched during text extraction,
  profiling, a box map, a render and ocrmypdf's rasterising
- **THEN** none is made without the lock

#### Scenario: A failure releases the lock

- **WHEN** a PDF cannot be opened, or the work on it raises an error
- **THEN** the lock is free for the next request

#### Scenario: A long render does not hold up other PDF work

- **WHEN** a page raster is painted and encoded during a render
- **THEN** the lock is free

#### Scenario: An ocrmypdf whose lock cannot be shared

- **WHEN** the installed ocrmypdf has no pdfium lock to replace
- **THEN** OCR fails with an `OcrError` and does not run without the lock
