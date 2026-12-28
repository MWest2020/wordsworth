# public-names-are-not-pii

## Why

On 2026-12-27 the pilot's known question 3 ("Hoe zijn de 97.000 opvangplekken
volgens de verdeelsleutel over de provincies verdeeld?", dossier `Gooise Meren
Woo-publicatie 2022`) got no grounded answer. The right document reached the
model, but the province names in its distribution table were pseudonymised as
`[LOCATION:…]`: a row of tokens with figures, which no model can turn into an
answer. Retrieval worked; de-identification had removed the subject of the
question.

Mark decided (mail, 2026-12-28 20:31): "Wordsworth: namen provincies, steden en
overheden zijn nooit PII, het zijn geen personen."

## Why this is right under the AVG (for a DPIA reader)

Personal data is information about an identified or identifiable **natural
person** (AVG art. 4(1)). A province, a municipality, a city or a country is
not a person, and neither is a ministry, an agency, a court or a council: these
are places and public bodies. Their names identify nobody, and masking them
protects nobody. It does cost something: a Woo document about the distribution
of asylum places over the provinces cannot be read, searched or answered from
once the provinces are tokens. Mark said the same of government bodies on
2026-09-20 ("bestuursorganen zijn natuurlijk niet PII"); that decision was
applied name by name in `lists/allow.json`. This change applies it to every
Dutch place and government body, from open registers instead of by hand.

What stays masked, unchanged: names of natural persons, and every other kind of
personal data (BSN, IBAN, e-mail, telephone, postcode, street and house number,
dates, special categories). Three cases where a place name **is** part of a
person's data are named and kept masked:

- **A person's home address.** Street, house number and postcode are masked as
  before. The place directly after a household postcode (or after a street with
  a house number) is masked with them, because there it is part of the address
  of a natural person. A PO box address is an organisation's contact address
  and keeps its place readable, as its postcode already does.
- **A surname that is a place.** `de Vries`, `van Dongen`, `Hoorn`: many Dutch
  surnames are place names. Where the place stands in the position of a
  surname (after a particle that follows a name, an initial or a title; after a
  capitalised particle; directly after a detected person), it is part of a
  person's name and stays masked.
- **A company that may be an eenmanszaak.** A one-person business is a natural
  person. Organisations stay masked as a type, as before; only government
  bodies from the government's own register are exempted, by name. A company
  named after a place (`Bakkerij Utrecht`) is not a public name.

A role with a place is not a name: `de burgemeester van Utrecht` keeps
`Utrecht` readable, and the person's name, when it is there, stays masked.

## What changes

- `lists/public-names.json` (new, ~100 kB): Dutch provinces (12), municipalities
  (342), woonplaatsen (2,361), countries (197 plus a supplement), government
  bodies (1,699) and the 44 regions bodies are named after (`Veiligheidsregio
  Twente` -> `Twente`; the pilot's table lists the 25 safety regions),
  built by `scripts/build_public_names.py` from open data, with the URL, sha256
  and licence of every source recorded in the file:
  CBS StatLine 86312NED *Woonplaatsen in Nederland 2026* (CC BY 4.0), the
  Register van Overheidsorganisaties export (CC0) and Wikidata (CC0), plus a
  short supplement with a reason per entry (`Den Haag`, `Friesland`,
  `Gedeputeerde Staten`, …).
- `src/wordsworth/public_names.py` (new): drops a LOCATION or ORGANIZATION
  detection whose whole value is a public name, after the allow/deny lists,
  with the three guards above. PERSON (except a bare role), ADDRESS and every
  other type are never exempted.
- `DetectionLists` loads the file from the lists directory and includes it in
  `lists_hash`, so the audit record of every document names the list version,
  `only_outdated` selects the documents processed before it, and a redacted
  PDF made under the old list is reported stale.
- The audit aggregate gains a layer `public_name` with the count of dropped
  detections per type (counts only, never a value).

## Out of scope

- The irreversible `OpenAnonymiserAnonymizer`: the service redacts server-side,
  so no list can un-redact its output (as for `allow.json`). Production runs the
  reversible driver.
- Foreign cities, regions and natural areas (`Veluwe`, `Gooi`): not in the
  decision's scope; they stay as the detector and `allow.json` have them.
- A deployment without a lists directory keeps masking every place: the safe
  side.

## Impact

- Specs: `anonymization` (ADDED, three requirements).
- Code: `src/wordsworth/public_names.py`, `public_names_guard.py`, `public_names_scan.py` (new), `src/wordsworth/detection_lists.py`,
  `src/wordsworth/pseudonymizer.py` (the call and one aggregate line),
  `scripts/build_public_names.py` (new).
- Data: `lists/public-names.json` (new).
- Tests: `tests/test_public_names.py` (new); one test in
  `tests/test_allow_list_veiligheid.py` used `gemeente Bussum` as an example of
  a value that must stay masked, which it no longer is.
- Operation: the existing corpus is re-anonymised through the reprocess path
  (`only_outdated`), at night, with a rollback (design.md).
