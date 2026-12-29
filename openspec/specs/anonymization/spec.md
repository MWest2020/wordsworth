# anonymization Specification

## Purpose

Removing PII irreversibly, and being deliberate about what "removing" means.

This is the step the whole privacy promise rests on, so the design refuses
several tempting shortcuts. Detection is **deterministic** — the same document
gives the same result, because an anonymiser whose output depends on the day you
ran it cannot be audited. Replacement is **irreversible**: no key, no mapping, no
"we could get it back if we had to". That is what separates this from
pseudonymisation, and blurring the line would make the legal basis unclear for
both.

**Feedback is recorded, not auto-applied.** A missed name is valuable
information, but an allow/deny list that updates itself from feedback is a
detection rule nobody reviewed acting on real documents. Lists are versioned and
changed on purpose.

## Requirements

### Requirement: Anonymizer driver protocol

Anonymization SHALL be accessed through an `Anonymizer` protocol that takes text
and returns the anonymized text plus a per-type replacement count. The pipeline
SHALL depend on the protocol, never on a concrete engine, so that a different
engine (e.g. OpenAnonymiser) can be substituted without pipeline changes.

#### Scenario: A custom driver is used when injected

- **WHEN** a caller injects an alternative object satisfying the `Anonymizer`
  protocol
- **THEN** the pipeline uses it for the anonymize step instead of the default

### Requirement: Deterministic PII detection

The interim `DeterministicAnonymizer` SHALL detect and irreversibly replace, with
typed placeholders, only high-precision deterministic PII: BSN (validated by the
elfproef), IBAN (validated by mod-97), email addresses, and Dutch postcodes. A
candidate that fails its validation SHALL be left untouched.

A detector MAY carry a **context rule** that rejects a match on the grounds of
what surrounds it, where the value alone cannot decide. The postcode detector
carries exactly one: a postcode directly preceded by `Postbus <number>` is the
contact address of an organisation, not a household, and SHALL be left readable —
redacting it makes a decision unreadable without protecting anyone. The rule SHALL
be defined once, in the shared detector table, so that every path that replaces
PII applies the same exceptions.

A context rule SHALL be written so that text rewritten by detectors running
earlier cannot change its answer. The detectors run in sequence and each replaces
values with placeholders of a different length, so a rule that merely scans a
window backwards would have a reach that shifts with whatever happened to precede
the match — the same rule, on the same source, answering differently depending on
how many email addresses came before. Requiring the marker to sit **directly**
before the match is what rules that out: if nothing stood between them in the
source, nothing was replaced there either; and an inserted placeholder can only
break such a match, never create one.

#### Scenario: Valid BSN is replaced

- **WHEN** the text contains a 9-digit number that passes the elfproef
- **THEN** it is replaced by `[BSN]` and the BSN count increments

#### Scenario: Invalid BSN is left untouched

- **WHEN** the text contains a 9-digit number that fails the elfproef
- **THEN** it is not replaced and the BSN count does not increment

#### Scenario: Valid IBAN is replaced

- **WHEN** the text contains an IBAN-shaped string that passes mod-97
- **THEN** it is replaced by `[IBAN]` and the IBAN count increments

#### Scenario: Email is replaced

- **WHEN** the text contains an email address
- **THEN** it is replaced by `[EMAIL]` and the email count increments

#### Scenario: A PO box keeps its postcode

- **WHEN** the text contains `Postbus 250, 6800 GD Arnhem`
- **THEN** the postcode is left readable and the postcode count does not increment

#### Scenario: A street address loses its postcode

- **WHEN** the text contains `Brinklaan 35, 1404 GZ Bussum`
- **THEN** the postcode is replaced and the postcode count increments

#### Scenario: An earlier replacement does not change the answer

- **WHEN** the same PO box line is de-identified twice, once with an email address
  on the line before it and once without
- **THEN** the postcode is left readable in both cases

#### Scenario: A marker that is not directly before the postcode does not count

- **WHEN** the text contains `Postbus 16005` and a line of other text before
  `3500 DA`
- **THEN** the postcode is replaced, because the rule requires the marker directly
  before the match

### Requirement: Irreversible replacement

Replacement SHALL be irreversible: placeholders SHALL carry no mapping back to
the original value. Reversible handling is out of scope (pseudonymization).

#### Scenario: Placeholders are not reversible

- **WHEN** a value is replaced
- **THEN** the output contains only the typed placeholder, with no stored mapping
  from placeholder to original value

### Requirement: Versioned allow/deny lists refine detection

After detection, wordsworth SHALL apply git-versioned allow and deny lists:
a typed deny rule SHALL add detections (layer `list`, score 1.0), and a typed
allow rule SHALL then remove detections of that type whose value fully matches
the pattern — whether a detector found them or a deny rule added them. Allow
SHALL win over deny for the same type, so an exception can be stated next to
the rule it is an exception to. Where wordsworth does not control the
substitution (the irreversible service-side driver) only the deny list applies.
The lists' content hash SHALL be recorded in the de-identify audit record, and
suppressed detections SHALL be counted.

#### Scenario: Typed false positive is suppressed

- **WHEN** `allow.json` has `{"PERSON": ["^Jansen BV$"]}` and the detector tags
  `Jansen BV` as PERSON
- **THEN** the value is not redacted and `suppressed_by_list.PERSON == 1`

#### Scenario: Allow never crosses types

- **WHEN** the same allow rule exists and `Jansen BV` is detected as
  ORGANIZATION
- **THEN** the detection is kept

#### Scenario: An allow rule exempts a deny match of its own type

- **WHEN** `deny.json` matches every web address as `URL` and `allow.json`
  lists `wetten.overheid.nl` for `URL`
- **THEN** `https://wetten.overheid.nl/BWBR0045754` is not redacted, and
  `www.eazwind.nl` in the same text still is

### Requirement: Een allow-regel draagt een reden

Every entry in the allow list SHALL carry a human-readable reason, stored beside
the pattern in the same file.

An allow list is the one place in this system where a change quietly results in
*less* pseudonymisation. A bare list of words is a list nobody can review: a
reader cannot tell `^gemeente$` (an ordinary noun) from an entry that silently
exempts a surname. The reason is what makes review possible. A deny rule adds
protection, so there a bare pattern is enough.

#### Scenario: An entry without a reason is refused

- **WHEN** the lists are loaded and an allow entry has no reason
- **THEN** loading fails, and no list is applied

### Requirement: Een allow-regel mag geen bekende PII onderdrukken

The allow list SHALL be checked against the evaluation corpus, where the seeded
PII values are known, and an entry that suppresses a seeded value SHALL fail the
check. The check SHALL also cover the **individual words** of a seeded value.

This is the guard that makes an allow list safe to have at all. Without a corpus
whose answers are known, every entry is a matter of trust; with one, "this rule
hides real PII" is a fact that can be established before the rule ships. The
individual words matter because the corpus seeds full names (`Hendrik de
Vries`) while the detector also yields bare surnames — a rule `^vries$` is
exactly the dangerous case, and a check on the full value alone lets it through.

#### Scenario: A rule that hides a seeded value is caught

- **WHEN** an allow entry matches a value the evaluation corpus seeded as PII,
  or one of that value's individual words
- **THEN** the check fails and names the entry

#### Scenario: Recall does not drop

- **WHEN** the evaluation is run with and without the lists
- **THEN** the recall on seeded PII is unchanged

### Requirement: De lijst leeft in de repo, niet in de omgeving

The lists SHALL be versioned in the repository and shipped with the application
image, and SHALL NOT be supplied by an environment that can be changed without
review.

The lists' content hash is recorded in every de-identification record so that a
document can be traced to the rules that produced it. A hash that points at
something anyone could have edited in place is a number without provenance.

#### Scenario: A document can be traced to reviewed rules

- **WHEN** an auditor takes the lists hash from a document's record
- **THEN** it identifies a reviewed commit

### Requirement: A street with a house number is an address

Detection SHALL treat a Dutch street name followed by a house number as an
address, also when no postcode accompanies it.

In a Woo file about a building permit the building *is* the case: from an
address to an owner is one land-registry lookup. The earlier pattern found the
postcode and the place name and left `Industrieweg 23a` standing — which is the
half that identifies. A home address is personal data unless something marks it
otherwise (Mark, 2026-09-22); an organisation's `Postbus` contact address is
that exception and SHALL NOT be detected as one.

The pattern SHALL be anchored on street-like endings and SHALL NOT be a general
"capitalised word followed by a number", which would swallow `Artikel 5` and
`bijlage 3`. Street and house number SHALL form ONE span: what identifies a
person is the pair, a street alone is a place and a number alone is nothing.

#### Scenario: A street with a number is detected without a postcode

- **WHEN** a document contains `Amsterdamsestraatweg 65a` and no postcode nearby
- **THEN** it is detected as an address

#### Scenario: A legal reference is not an address

- **WHEN** a document contains `Artikel 5` or `bijlage 3`
- **THEN** neither is detected as an address

#### Scenario: A post-office box is not a home address

- **WHEN** a document contains `Postbus 1234, 1234 AB Haarlem`
- **THEN** it is not detected as an address

### Requirement: A detection change is measured before it is called fixed

The effect of a change to detection SHALL be measured on the evaluation corpus,
where the seeded values are known, and the number SHALL be recorded with its
date alongside the existing measurements.

Without a number, "detection improved" is a feeling, and this is the part of the
system where a feeling is the least useful thing to have. The measurement SHALL
be taken against the **action** — what the layer that constitutes the change did
— and not against a shape in the result that can arise without that action.

#### Scenario: The measurement is repeatable

- **WHEN** the evaluation corpus is generated and processed
- **THEN** the count of seeded values that survive into the stored text is
  reported

#### Scenario: What the corpus labels decides what can be measured

- **WHEN** a value is not seeded as PII in the evaluation corpus
- **THEN** a detector that finds it scores as a false positive, so changing what
  counts as PII is a change to the corpus first and to the detector second

### Requirement: Feedback is recorded, not auto-applied

`POST /documents/{id}/feedback` SHALL append an audit record describing a
false positive or false negative by type and token, never by clear value, and
SHALL NOT modify any list.

#### Scenario: Feedback leaves lists untouched

- **WHEN** feedback is posted
- **THEN** an audit record exists and the list hash in the next run is unchanged

### Requirement: A web address is personal data unless it is a known public host

Detection SHALL treat a web address — `http://`, `https://` or `www.` followed
by a host — as a `URL`, unless its host is on the installation's list of public
hosts. Trailing punctuation SHALL NOT be part of the value.

A party's own website identifies the party as surely as its name does: in a Woo
file, `www.jansen-bv.nl` is the company, and the company can be a person. A
government reference such as `wetten.overheid.nl` is not personal data, and
replacing it makes a decision unreadable without protecting anyone. The line
between the two is not a pattern but a list, and every entry on it SHALL carry
a reason.

The detection SHALL NOT depend on the name inside the address being detected
elsewhere. That dependency is what failed here: the heading carrying the name
was never detected, so nothing tied the address to it.

#### Scenario: A company website is detected

- **WHEN** a document contains `www.eazwind.nl`, on its own or in a sentence
- **THEN** it is detected as `URL`

#### Scenario: A listed public host is left alone

- **WHEN** a document contains `https://wetten.overheid.nl/BWBR0045754`
- **THEN** it is not detected

#### Scenario: Sentence punctuation stays outside the value

- **WHEN** a document contains `Zie www.eazwind.nl.`
- **THEN** the detected value is `www.eazwind.nl`, without the full stop

#### Scenario: An e-mail address is not also a web address

- **WHEN** a document contains `info@eazwind.nl`
- **THEN** it is detected once, as `EMAIL`

### Requirement: The host of an allowed web address stays whole

When an allow rule exempts a web address from URL detection, entity
replacement SHALL NOT replace any value inside that address's host (scheme,
subdomains, domain, port). Values inside the address's path, query or fragment
SHALL be replaced as anywhere else. The fail-hard survivor check SHALL NOT
count a value that appears only inside a protected host.

#### Scenario: A name found elsewhere is not replaced inside an allowed host

- **GIVEN** `https://www.gooisemeren.nl` is allowed, and `gooisemeren` is
  detected as LOCATION elsewhere in the document
- **WHEN** the document is de-identified
- **THEN** the output contains `https://www.gooisemeren.nl` unchanged
- **AND** the other occurrence of `gooisemeren` is a LOCATION token
- **AND** the document is not rejected

#### Scenario: A name in the path of an allowed address is still replaced

- **GIVEN** `https://www.gooisemeren.nl/raad/jansen` is allowed, and `jansen`
  is detected as PERSON
- **WHEN** the document is de-identified
- **THEN** the output contains `https://www.gooisemeren.nl/raad/` followed by
  a PERSON token, and `jansen` does not appear in clear

#### Scenario: An address that is not allowed is unaffected

- **GIVEN** `www.eazwind.nl` is not allowed
- **WHEN** the document is de-identified
- **THEN** it becomes a URL token, as before

### Requirement: A value that survives replacement is reported without the value

When a detected value is still present after replacement, the system SHALL
refuse to emit the text and SHALL raise `AnonymizationInvariantError` with code
`waarde-overleefde-vervanging`. The error, the logs and the audit trail SHALL
carry only the PII type, the length, the counts and the word count of the value,
never the value.

#### Scenario: The text is refused

- **WHEN** a detected value is still in the text after replacement
- **THEN** the error is raised, no anonymised text is emitted, and the error
  carries type, length and counts only

#### Scenario: The error is not retried as transient

- **WHEN** the error is raised for a document
- **THEN** the document counts as `failed`, not `retryable`

### Requirement: The over-detection baseline is recorded as counts, per type

The over-detection baseline SHALL be measured on synthetic or fixture sentences,
never on the pilot corpus, with and without the current lists, and recorded with
its date in `docs/explanation/meting-overdetectie-07.md`: precision, recall,
leaks and false positives, per type. The record SHALL be labelled "what
detection would do now on this text", not "what it did". If OpenAnonymiser is
unreachable the report SHALL say "not run" and SHALL NOT show a
deterministic-only table as the baseline. How the values `statushouders`, `bewoners`,
`woningcorporaties`, `juni` and `wereldvluchtelingendag` are typed today SHALL be
recorded as counts per type. The record SHALL contain no document text.

#### Scenario: The baseline is recorded with its date

- **WHEN** the baseline measurement is taken
- **THEN** `meting-overdetectie-07.md` holds precision, recall, leaks and false
  positives per type, with and without lists, and the date

#### Scenario: OpenAnonymiser is unreachable

- **WHEN** the measurement runs and OpenAnonymiser cannot be reached
- **THEN** the report says "not run" and shows no table

#### Scenario: The five words are counted, not quoted from documents

- **WHEN** the record says how the five words are typed today
- **THEN** it gives a count per type for each word and no sentence or passage
  from any document

### Requirement: No measurement or diagnostic logs a value

Nothing that measures or diagnoses detection SHALL log, print or write a detected
value or the text around it. Output SHALL be counts, types and identifiers that
carry no personal data.

#### Scenario: A measurement run writes no value

- **WHEN** the evaluation or a diagnostic over stored runs completes
- **THEN** its output, logs and report contain counts per type and no detected
  value

### Requirement: A name with a Dutch particle is one person

In the reversible driver, detection SHALL treat a first name, a Dutch particle
(`van`, `van der`, `van den`, `de`, `ter`, `ten`) and a last name as ONE
`PERSON` span with layer `dutch_particle_name`, found by its own pattern. It
SHALL NOT turn ordinary text or an institution's name into a `PERSON`. The
irreversible `OpenAnonymiserAnonymizer` is out of scope.

#### Scenario: A name with each particle is one PERSON

- **WHEN** a synthetic name is built with each of `van`, `van der`, `van den`,
  `de`, `ter` and `ten` between a first name and a last name
- **THEN** each is detected as one `PERSON` span covering the whole name

#### Scenario: The irreversible driver is out of scope

- **WHEN** a document is de-identified by the irreversible
  `OpenAnonymiserAnonymizer`
- **THEN** this requirement does not apply and the rule does not run

#### Scenario: The detection carries its own layer name

- **WHEN** such a name is detected
- **THEN** the detection's layer is `dutch_particle_name`

#### Scenario: No part of the name stays readable

- **WHEN** a document containing such a name is de-identified
- **THEN** the full name (first name, particle and last name together) does not
  appear in the output; an unrelated `van` or `de` elsewhere in the text is
  replaced by value and may remain

#### Scenario: A lowercase particle in ordinary text is not a name

- **WHEN** a sentence contains `de` or `van` between ordinary lowercase words
- **THEN** no `PERSON` is detected

#### Scenario: Raad van State is not a name

- **WHEN** a sentence contains `Raad van State`
- **THEN** no `PERSON` is detected for it

#### Scenario: Kamer van Koophandel is not a name

- **WHEN** a sentence contains `Kamer van Koophandel`
- **THEN** no `PERSON` is detected for it

#### Scenario: Ministerie van Binnenlandse Zaken is not a name

- **WHEN** a sentence contains `Ministerie van Binnenlandse Zaken`
- **THEN** no `PERSON` is detected for it

#### Scenario: Vereniging van Eigenaren is not a name

- **WHEN** a sentence contains `Vereniging van Eigenaren`
- **THEN** no `PERSON` is detected for it

#### Scenario: Hoogheemraadschap van Rijnland is not a name

- **WHEN** a sentence contains `Hoogheemraadschap van Rijnland`
- **THEN** no `PERSON` is detected for it

### Requirement: The particle rule is anchored on a first-name gazetteer

The rule SHALL match only when the word before the particle is an entry of a
first-name gazetteer shipped inside the package. Every entry SHALL carry a
reason, and the loader SHALL refuse an entry without one. A missing or
unreadable gazetteer SHALL be a hard error, not an empty list.

#### Scenario: A word that is not a listed first name is not a name

- **WHEN** a capitalised word that is not in the gazetteer stands before a
  particle and a capitalised word
- **THEN** no `PERSON` is detected for it

#### Scenario: A gazetteer entry without a reason is refused

- **WHEN** the gazetteer is loaded with an entry that has no reason, or a blank
  one
- **THEN** loading fails and names the entry

#### Scenario: A missing gazetteer is an error

- **WHEN** the gazetteer file is absent or unreadable
- **THEN** the rule fails loudly and does not run with an empty list

#### Scenario: The gazetteer ships inside the package

- **WHEN** wordsworth is installed without any detection-lists directory
- **THEN** the gazetteer is found inside the package and the rule runs; no
  deployment needs a file of its own for it

### Requirement: The gazetteer leaves out common words and stays out of lists_hash

A first name that is also a common capitalised word at sentence start (`Ton`,
`Wil`, `Bart`) SHALL NOT be a gazetteer entry. This costs recall on purpose: of
the 14 seeded first names in `eval/synthetic.py`, `Ton` and `Bart` stay
unmatched, a known and accepted miss traded for precision. The gazetteer file
SHALL NOT be part of `lists_hash`.

#### Scenario: A first name that is a common word is excluded

- **WHEN** the shipped gazetteer is listed
- **THEN** it holds none of `Ton`, `Wil` and `Bart`

#### Scenario: The excluded names stay unmatched

- **WHEN** `Ton` or `Bart` stands before a particle and a last name
- **THEN** no `PERSON` is detected by this rule, a known and accepted miss

#### Scenario: A gazetteer change does not alter lists_hash

- **WHEN** the gazetteer file changes
- **THEN** `lists_hash` is unchanged

### Requirement: The particle rule is not a deterministic detector

The rule SHALL NOT be a row in `detectors.DETECTORS`, so the anonymizer, the
pseudonymizer, `find_deterministic()`, the PII evaluation's deterministic layer
and the dataset column validation report what they reported before.

#### Scenario: The detector table is unchanged

- **WHEN** the labels in `detectors.DETECTORS` are listed
- **THEN** they are `bsn`, `iban`, `email` and `postcode`, and no other

#### Scenario: find_deterministic ignores a name with a particle

- **WHEN** `find_deterministic()` is given a text holding a first name, a
  particle and a last name
- **THEN** it returns no hit for that name

#### Scenario: The PII evaluation's deterministic layer is unchanged

- **WHEN** the deterministic layer of the PII evaluation runs on a text holding
  such a name
- **THEN** it predicts no entity for it

### Requirement: The audit aggregate counts a person once

When a shorter detected `PERSON` value lies inside a longer `PERSON` value
of the same document, such as the bare first name returned next to the full-name
span, the per-layer audit aggregate SHALL drop every detection of the shorter value
and keep the rows of the longer one, so the person counts once per detection of
the longer value. Equal values SHALL keep one row per occurrence, as before. Containment SHALL be decided by value
(whole words of the shorter value occurring as whole words in the longer one),
not by offsets. Only the aggregate is affected; what is replaced in the text SHALL NOT
change.

#### Scenario: A bare first name next to the full name adds no row

- **WHEN** an entity layer returns the bare first name and the full name of the
  same person
- **THEN** the aggregate holds only the full-name rows, and the bare first name
  adds none

#### Scenario: Replacement is unaffected by the deduplication

- **WHEN** the same text is de-identified with and without the deduplication
- **THEN** the output text is identical

#### Scenario: Two people sharing a first name are both counted

- **WHEN** a document names two different people with the same first name and
  different last names, and an entity layer also returns the bare first name
- **THEN** the aggregate holds two rows, one per full name, and the bare first
  name adds none

#### Scenario: Equal values keep one row per occurrence

- **WHEN** an entity layer returns the same `PERSON` value twice
- **THEN** the aggregate holds two rows for it, as before this change

### Requirement: The particle rule is measurable as its own evaluation layer

The PII evaluation (`eval/pii_run.py`) and the overdetection run
(`eval/overdetection_run.py`) SHALL offer `dutch_particle_name` as an explicit,
opt-in layer; their default layers SHALL stay `deterministic,openanonymiser`.
Results SHALL be reported as measured: the second PERSON number is full-pipeline
recall, recall on real documents is stated as unknown, and a run that cannot
reach the service records "not run", never an estimate.

#### Scenario: The rule is measurable as its own layer

- **WHEN** the PII evaluation is run with the layer `dutch_particle_name` added
  to its default layers
- **THEN** that layer detects the name as `PERSON`, and the default layers,
  run without it, give the results they gave before

#### Scenario: Recall on real documents is not claimed

- **WHEN** the measurements are recorded
- **THEN** the evaluation docs state that recall on real documents is unknown
  and that the Gooise Meren miss is not closed by this change

### Requirement: The gazetteer is braked by the evaluation corpus

Every entry of the first-name gazetteer SHALL be tested against the evaluation
corpus and against a fixed set of Dutch sentences, in the manner of the
allow-list brake (`tests/test_allow_list_veiligheid.py`): an entry that turns
ordinary text into a `PERSON` is a fact established before roll-out, not a
matter of trust. The brake proves that the rule is exercised and that no
`Ton`-shaped entry is shipped; it does not prove the gazetteer is complete.

#### Scenario: Every gazetteer entry is tested against the corpus

- **WHEN** the brake test runs
- **THEN** each entry of the shipped gazetteer has been tested against the
  evaluation corpus, and an entry that produces a `PERSON` from ordinary text
  fails the test with a message naming that entry

#### Scenario: An entry the corpus never emits is not counted as passed

- **WHEN** the brake test runs and a shipped entry does not occur in the
  generated corpus as a first name before a particle and last name
- **THEN** the test fails and names that entry as not exercised, rather than
  passing it for lack of a false `PERSON`

#### Scenario: Every entry is run over sentences in the shape the rule matches

- **WHEN** the brake test runs every gazetteer entry over a fixed set of Dutch
  sentences in which the entry stands before a particle and a capitalised
  surname, each sentence stating its expectation and each `PERSON` sentence
  stating its expected full name
- **THEN** every entry gives the stated expectation on every sentence, at least
  one sentence per particle expects a `PERSON` for the stated full name and gets
  it, and a sentence without a stated expectation fails the test; this proves
  the rule is exercised and that no `Ton`-shaped entry is shipped, not that the
  gazetteer is complete

### Requirement: Re-anonymisation after a detection change is checked by counts only

When documents are re-anonymised because of a detection change, the system SHALL
log, per document, the number of distinct pseudonyms per type in its stored
text before and after, and how many were added and removed, and SHALL return
the same numbers per document in the answer of the reprocess call. The line
SHALL be written only after the document's re-anonymisation is committed. The
check SHALL NOT log, print, return or write a detected value, a pseudonym
token, the text around it, or an offset.

#### Scenario: Counts before and after are logged

- **WHEN** a document is re-anonymised through the reprocess path
- **THEN** the number of distinct pseudonyms per type before and after is
  logged for that document

#### Scenario: The counts are in the answer

- **WHEN** a reprocess call re-anonymises a document
- **THEN** its answer holds, for that document, the counts per type before,
  after, added and removed, and no token or value

#### Scenario: A failed commit logs nothing

- **WHEN** the re-anonymisation of a document is not committed
- **THEN** no counts are logged or returned for it

#### Scenario: A replaced token is visible

- **WHEN** re-anonymising replaces one pseudonym of a type by another, so that
  the total for that type is unchanged
- **THEN** the log line for that document says one was added and one removed

#### Scenario: The check logs no value

- **WHEN** the check completes for a document that holds a detected name
- **THEN** its output and logs contain counts per type and no detected value,
  token, text or offset

#### Scenario: A document that was not re-anonymised

- **WHEN** a document is skipped or its re-anonymisation fails
- **THEN** no counts are logged for it and its outcome is reported as before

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

A place (woonplaats, municipality, province, country or region) SHALL be left
readable in a document only when every occurrence of the value stands in a
context known to be about a place (after a locative word such as `in`, `te`, `gemeente`; after lower-case
`van` following a lower-case word or a heading noun; a table row, a dateline,
a column next to numbers or public names; after a PO-box postcode; in a list of
public names). A one-word body SHALL be left readable unless an occurrence is
hyphenated to a name; an abbreviation matches only as written. For all of them the value SHALL stay pseudonymised when it is a word of
a detected person's name, or an occurrence stands after a title or initials,
before a surname-first suffix (`, H. de`), in a hyphenated name, or as the
place of a home address (after a household postcode, a street with a house
number, or a detected address). A woonplaats whose name starts with a particle
(`De Waal`), and a one-word body shaped like a surname (`Stark`), SHALL NOT be
a public name unless it is a municipality or named in the supplement. A
detection added by a deny rule SHALL never be dropped as public. Because
replacement is by value, a value that stays masked is masked everywhere in that
document. A PO-box address is an organisation's contact address and keeps its
place readable. A `PERSON` detection that is only a role a place has one of, a
lower-case `van` or `voor` and a public name (`de burgemeester van Utrecht`) is not a person's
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
