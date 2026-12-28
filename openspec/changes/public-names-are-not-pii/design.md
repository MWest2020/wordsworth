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
- **Name position**, on the text before the occurrence, on the same line:
  a capitalised particle (`Van Dongen`, `De Vries`); a short particle (`de`,
  `den`, `der`, `ter`, `ten`; these never stand before a bare place in prose);
  `van …` after a capitalised word that is not a role or body word, an initial
  or a title; a title or an initial directly (`mevrouw Hoorn`, `J. Hoorn`); or
  a detected PERSON value directly before, with or without a particle
  (`Sanne Elst`). Lower-case `van` after a lower-case word is prose
  (`de burgemeester van Utrecht`) and does not count.
- **Home address**: directly after a postcode token (the deterministic pass
  has run; a PO-box postcode stays readable, so it is no token) or after
  `<street> <number>`.
- **Roles**: a PERSON value that is exactly a role (burgemeester, wethouder,
  minister, …), optionally `van`/`der`/`voor`, and a public name, is dropped.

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
