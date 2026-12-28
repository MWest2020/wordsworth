## ADDED Requirements

### Requirement: Places and government bodies are not personal data

In the reversible driver, a detection of type `LOCATION` or `ORGANIZATION` (or
their Dutch spellings) whose whole value is a public name SHALL NOT be
pseudonymised. A public name is a Dutch province, municipality or woonplaats, a
country, or a government body, as listed in `public-names.json` in the lists
directory, or a body word followed by a listed name (`gemeente Utrecht`,
`provincie Gelderland`). Every other type, and a value that is only partly a
public name, SHALL be pseudonymised exactly as before.

Personal data is information about a natural person (AVG art. 4(1)). A place
or a public body is not a person; masking its name protects nobody and makes a
Woo document about provinces or municipalities unreadable (Mark, 2026-12-28:
"namen provincies, steden en overheden zijn nooit PII, het zijn geen personen").
Government bodies are exempted by name from the government's own register,
never as a type, because an organisation can be a natural person's
eenmanszaak.

#### Scenario: The province names of a distribution table stay readable

- **WHEN** a table of the twelve provinces with figures is de-identified and
  the detector reports each province as `LOCATION`
- **THEN** every province name is readable in the stored text and a person's
  name in the same document is a token

#### Scenario: A government body stays readable

- **WHEN** `Ministerie van Asiel en Migratie`, `COA` or `gemeente Gooise Meren`
  is detected as `ORGANIZATION`
- **THEN** it is readable in the stored text

#### Scenario: A company stays masked

- **WHEN** `Jansen Advies` or `Bakkerij Utrecht` is detected as `ORGANIZATION`
- **THEN** it is a token, because a company is not a public name

#### Scenario: Other types are never exempted

- **WHEN** `Utrecht` is detected as `PERSON`, `ADDRESS` or any type other than
  `LOCATION` or `ORGANIZATION`
- **THEN** it is a token

#### Scenario: Without the list nothing changes

- **WHEN** the lists directory holds no `public-names.json`
- **THEN** places are pseudonymised as before

### Requirement: A place name that is part of a person's data stays masked

A town (woonplaats or municipality) SHALL be left readable in a document only
when every occurrence of the value stands in a context known to be about a
place (after a locative word such as `in`, `te`, `gemeente`; after lower-case
`van` following a lower-case word or a heading noun; a table row, a dateline,
a column next to numbers or public names; after a PO-box postcode; in a list of
public names). A province, country, region or one-word body SHALL be left
readable unless an occurrence stands in the position of a surname (after a
capitalised or short particle, after a particle that follows a name, after a
hyphen). For all of them the value SHALL stay pseudonymised when it is a word of
a detected person's name, or an occurrence stands after a title or initials,
before a surname-first suffix (`, H. de`), in a hyphenated name, or as the
place of a home address (after a household postcode, a street with a house
number, or a detected address). A woonplaats whose name starts with a particle
(`De Waal`), and a one-word body shaped like a surname (`Stark`), SHALL NOT be
a public name unless it is a municipality or named in the supplement. A
detection added by a deny rule SHALL never be dropped as public. Because
replacement is by value, a value that stays masked is masked everywhere in that
document. A PO-box address is an organisation's contact address and keeps its
place readable. A `PERSON` detection that is only a role, a lower-case `van`
or `voor` and a public name (`de burgemeester van Utrecht`) is not a person's
name and SHALL NOT be pseudonymised, unless that place is a word of another
detected person's name; a span that also holds a name SHALL be.

Many Dutch surnames are place names (`de Vries`, `van Dongen`), and the
detector sometimes reports such a surname as a place. Masking the place in those
positions errs towards protection: it can over-mask a village, never leave a
surname readable.

#### Scenario: A surname that is a village stays masked

- **WHEN** `Hendrik de Vries` is in a document and the detector reports `Vries`
  as `LOCATION`, with or without `Hendrik` as `PERSON`
- **THEN** `Vries` is a token everywhere in that document

#### Scenario: A full name protects the lone surname

- **WHEN** `Sanne Elst` is detected as `PERSON` and `Elst` elsewhere in the
  document as `LOCATION`
- **THEN** `Elst` is a token everywhere in that document

#### Scenario: A town in an unknown context stays masked

- **WHEN** a document holds `Hoorn vraagt of de motie wordt aangehouden.` and
  the detector reports `Hoorn` as `LOCATION`
- **THEN** `Hoorn` is a token, because a sentence that starts with a town is
  not known to be about a place

#### Scenario: A deny rule wins

- **WHEN** a deny rule adds a `LOCATION` detection for a listed place
- **THEN** it is a token

#### Scenario: The place of a home address stays masked

- **WHEN** a document holds `Kerkstraat 12, 1234 AB Utrecht` and the detector
  reports `Utrecht` as `LOCATION`
- **THEN** street and number, postcode and `Utrecht` are tokens

#### Scenario: The place of a PO box stays readable

- **WHEN** a document holds `Provincie Utrecht, Postbus 80300, 3508 TH Utrecht`
- **THEN** `Utrecht` is readable

#### Scenario: A role keeps its place, a name is masked

- **WHEN** `de burgemeester van Utrecht, Sharon Dijksma` is de-identified with
  the name detected as `PERSON` and `Utrecht` as `LOCATION`, or the role alone
  as `PERSON`
- **THEN** `Utrecht` and the role are readable and the name is a token

#### Scenario: The evaluation corpus brakes the list

- **WHEN** every word of a seeded person's name that is a listed place is
  reported as `LOCATION` over the evaluation corpus
- **THEN** none of those words is readable in the output

### Requirement: The public-names list is reviewable and traced

`public-names.json` SHALL be generated from open datasets by
`scripts/build_public_names.py` and SHALL record, for every source, its URL,
the sha256 of the file read and its licence; a hand-added entry SHALL carry a
reason. Loading SHALL refuse a file without its provenance or with an empty
section. Its content SHALL be part of `lists_hash`, so each de-identification
record names the list version, `only_outdated` selects documents processed
under another version, and a redacted PDF made under another version is
reported stale. The number of detections dropped as public SHALL be recorded
per type in the audit aggregate under the layer `public_name`, as counts only.

#### Scenario: A list without provenance is refused

- **WHEN** the file lacks `_herkomst.sources` or a section is empty
- **THEN** loading the lists fails with an error naming what is missing

#### Scenario: The list is in the hash

- **WHEN** `public-names.json` is added to or changed in the lists directory
- **THEN** `lists_hash` changes

#### Scenario: Dropped detections are counted

- **WHEN** a document is de-identified and province names are dropped as public
- **THEN** its audit aggregate holds the count under `public_name`, and no value
