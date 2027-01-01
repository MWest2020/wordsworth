# pdf-redaction delta

## MODIFIED Requirements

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
