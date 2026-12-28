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

A place SHALL stay pseudonymised in a document when anywhere in it the same
value stands where a person's data stands: in the position of a surname (after
a particle that follows a name, an initial or a title; after a capitalised
particle or after `de`, `den`, `der`, `ter`, `ten`; directly after a title or
initials; directly after a detected person; after a hyphen; surname first),
or as the place of a home address (directly after a household postcode, after
a street with a house number, or after a detected address). A value that is a
word of a detected person's name (`Elst` when `Sanne Elst` is a person) SHALL
stay pseudonymised wherever it stands. A woonplaats whose name starts with a
particle (`De Waal`) SHALL NOT be a public name unless it is a municipality or
named in the supplement. A detection added by a deny rule SHALL never be
dropped as public. Because replacement is by value, the place is then masked everywhere in
that document. A PO-box address is an organisation's contact address and keeps
its place readable. A `PERSON` detection that is only a role, a lower-case `van` or
`voor` and a public name (`de burgemeester van Utrecht`) is not a person's name and SHALL NOT be
pseudonymised; a span that also holds a name SHALL be.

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
