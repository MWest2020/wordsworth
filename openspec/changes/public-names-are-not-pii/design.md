# Design

## Decided

- **A list in the lists directory, inside `lists_hash`.** It is an exemption
  list: the one kind of rule that removes protection, like `allow.json`. It
  ships in the image with the other lists, and its bytes are in the hash every
  de-identification record carries. That makes three existing mechanisms work
  without new code: the audit trail names the list version per document,
  `POST /reprocess {"only_outdated": true}` finds every document processed
  before it, and `redacted.pdf` answers `stale` until a document is
  re-anonymised. The first-name gazetteer stays out of the hash (its own
  requirement); this list is different because a change to it changes what is
  readable, in every document.
- **Generated, not typed.** `scripts/build_public_names.py` reads three open
  datasets and writes the file with the sha256 of each source file it read. A
  reviewer can rebuild it and compare. Edits go to `scripts/public_names_supplement.json`,
  each with a reason.
- **Whole-value match, two types only.** The value of a LOCATION or
  ORGANIZATION detection must, after collapsing whitespace, casefolding and
  unifying hyphens, equal a name in the list (also with diacritics folded, for
  OCR), or be a body word plus a listed name (`gemeente X`, `provincie X`,
  `college van B&W van X`, …). A leading article is dropped only before a body
  (`de gemeente Utrecht`), never before a bare place: `de Vries` is a surname,
  `Vries` a village in Drenthe.
- **Bodies from the register by type.** Ministries, ZBOs, agencies,
  inspectorates, advisory boards, courts, High Councils of State,
  municipalities, provinces, water boards, joint arrangements, police. Left
  out: "Organisatie met overheidsbemoeienis" (it holds B.V.s, and a company can
  be an eenmanszaak), private-law foundations, organisational units, generic
  plurals. The register's `functies` block names people and is never read.
  Abbreviations only of three characters or more.
- **The guards decide per value, for the whole document.** Replacement is by
  value (`_pseudonymize_entities`), so a value is either masked everywhere in a
  document or nowhere. If one occurrence stands in a name or home-address
  position, the value is masked everywhere in that document. That over-masks
  sometimes (a letter to `mevrouw Van Dongen` masks `Dongen` the village too);
  it never leaves a name readable because the same word is also a place.
- **Two tiers** (`public_names_guard.py`), after two review rounds showed that
  a list of surname shapes is never complete:
  - **Towns** (woonplaatsen, municipalities): many are surnames (`Hoorn`,
    `Dongen`, `Vries`). A town is readable only when **every** occurrence in
    the document stands in a context from a closed list known to be about a
    place: after `in`, `uit`, `vanuit`, `nabij`, `gemeente`, `provincie`,
    `regio`, ...; after `te` following a lower-case word (`gevestigd te`);
    after `van` following a closed list of nouns (`burgemeester van`,
    `inwoners van`, `Provinciale Staten van`); a table row with a neighbouring
    row of the same shape (`Huizen 120`), a dateline (`Bussum, 12 mei`), a
    column where two of the four nearest lines are places; after a readable
    (PO-box) postcode; in a comma list of places (`Huizen, Laren en Blaricum`).
    Anything else keeps it masked: possessives (`het bezwaar van Hoorn`),
    `naar`/`via`/`tussen` (they also stand before people), a sentence that
    starts with it (`Hoorn vraagt ...`), a name before it, a signature. An
    unknown context errs towards protection.
  - **Regions** (provinces, countries, the regions bodies are named after)
    are guarded the same way: `Limburg`, `Drenthe` and `Polen` are surnames
    too (fourth review round). The pilot's table is a column of regions, which
    the column rule accepts.
  - **One-word bodies** (abbreviations as written, `IND` but not `Rob` for
    `ROB`; long government words): readable unless hyphenated to a name.
  - **Roles**: only roles a place has one of (`burgemeester`, `griffier`,
    `gemeentesecretaris`, `dijkgraaf`, ...) with a place; `wethouder van
    Dongen` stays a person (too often an informal `wethouder Van Dongen`).
  - **Work is bounded**: every context check reads at most 120 characters
    around an occurrence and the address values are one compiled pattern, so
    the guard is linear in the document (tested on a 600 kB text).
  - **Vetoes for all**: a word of any detected PERSON value (`Elst` when
    `Sanne Elst` is a person) masks the value everywhere; so does a title or
    initials before it (`mevr. te Beek`, `J.P. Hoorn`), surname first after it
    (`Vries, H. de`), a hyphenated name, or a home address before it.
- **Places that start with a particle** (`De Waal`, `Den Hoorn`, `Ten Boer`)
  are often surnames: the build leaves the 67 such woonplaatsen out unless
  they are a municipality (`De Bilt`, `Den Helder`) or in the supplement
  (`Ter Apel`, `Den Haag`), and those are towns, so whitelisted.
- **One-word bodies shaped like a surname** (`Stark`, `Hecht`, `Blink`, joint
  arrangements in the register) are left out by the build; kept are
  abbreviations (`IND`, `COA`, `ZonMw`) and government words (`Politie`,
  `Belastingdienst`). An article is dropped before a body only when the body
  has several words or is an abbreviation (`het COA`).
- **Home address**: directly after a postcode token (the deterministic pass
  has run; a PO-box postcode stays readable, so it is no token), after
  `<street> <number>` (common street endings, house-number additions), or after
  a detected address, across a line break.
- **Roles**: a PERSON value that is exactly a role (burgemeester, wethouder,
  minister, ...), a lower-case `van` or `voor`, and a public name, is dropped.
  Without the preposition (`burgemeester Hoorn`) or with a capitalised particle
  (`directeur Van Dongen`) it is a person and stays masked.
- **A deny rule wins.** A detection a deny rule added is never dropped as
  public: a reviewer who forces a name to be masked is obeyed.
- **Deterministic build.** No build time in the file: the same sources give the
  same bytes and so the same `lists_hash`; a rebuild that changes nothing does
  not mark the corpus outdated.

## Re-anonymising the existing corpus

- The corpus: 568 documents, 7.3 M characters; the pilot dossier 415 documents,
  3.5 M characters (production, read-only, 2026-12-28).
- Path: the existing reprocess Job (`deploy/k8s/45-reprocess-job.yaml`), which
  re-derives the text from the stored original, runs the current detector,
  re-embeds, rebuilds passages and the box map, and keeps the old entry on a
  failure. No new code. Cost is GLiNER plus bge-m3 per document: hours, so it
  runs at night, pilot dossier first (`WORDSWORTH_REPROCESS_IDS`), the rest
  with `only_outdated`, which also resumes an interrupted run.
- Between the deploy and a document's turn, its `redacted.pdf` answers 409
  `stale`. The deploy is therefore done at night, right before the run.

## Rollback

- **Code**: revert the homelab digest bump; new ingests mask places again.
- **Data**: then run the same Job with `only_outdated` (the hash changes back,
  so every re-anonymised document is outdated again). Tokens are keyed HMACs of
  the value under unchanged keys, and neither the mapping store nor the
  pseudonym registry ever shrinks, so the old tokens come back identical and
  stay revealable: no data is lost. A grant or share that names a token keeps
  working.

## Rejected

- **Unmasking tokens in place** (decrypt each LOCATION/ORGANIZATION mapping and
  write the clear value into the stored text). Faster, but it is a bulk reveal
  outside the reveal gate, a second code path that writes the index, and it
  cannot see the PERSON detections the name guard needs.
- **Exempting LOCATION as a type.** Street names and named facilities are
  LOCATION too, and the decision is about provinces, cities and governments.
- **Entries in `allow.json`.** Four thousand regexes with a reason each would be
  unreviewable, and a regex cannot carry the name guard.
