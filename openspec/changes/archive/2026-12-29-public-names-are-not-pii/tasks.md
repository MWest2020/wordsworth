# Tasks

## 1. List and matcher
- [x] 1.1 `scripts/build_public_names.py` builds `lists/public-names.json` from
      CBS 86312NED, the ROO export and Wikidata, with URL, sha256 and licence of
      each source and a reason per supplement entry. Proved by:
      `test_the_shipped_list_says_where_it_came_from`.
- [x] 1.2 `src/wordsworth/public_names.py`: whole-value match for LOCATION and
      ORGANIZATION, body-word prefixes, article only before a body. Proved by:
      `test_a_government_body_stays_readable`,
      `test_a_place_or_country_stays_readable`,
      `test_other_types_are_never_exempt`.
- [x] 1.3 The pilot case. Proved by: `test_the_pilot_table_keeps_its_province_names`.
- [x] 1.4 Edge cases: surname that is a place, home address, PO box, role with a
      place, company/eenmanszaak. Proved by the tests of those names in
      `tests/test_public_names.py`, and the brake on the evaluation corpus
      (`test_no_seeded_surname_survives_as_a_place`, `de Vries` × 9 names).
- [x] 1.5 In `lists_hash`; refused without provenance. Proved by:
      `test_the_public_names_are_in_the_lists_hash`,
      `test_a_list_without_provenance_is_refused`.

## 2. Deploy and corpus
- [x] 2.1 Homelab digest bump (api + init-job), CI green, independent review.

      Eight rounds of independent review (agy) on #660; every failing input
      a round named is a test (`tests/test_public_names*.py`). The design moved
      from a list of surname shapes (rounds 1-2) to a closed list of place
      contexts (round 3 on), because each round found shapes the list missed.
      The last two rounds found only cost issues, fixed with tests. Merged
      green as 8540981; deployed 2026-12-28 23:37 CET (homelab#182, image
      `sha256:30fb0155...`, tag `sha-8540981`). In the running pod: lists hash
      `830659d030c4...`, 2,529 towns, 283 regions, 1,666 bodies; a probe kept
      `Groningen`, `Fryslân`, `Drenthe`, `Twente` and masked `Vries` after
      `Hendrik de`. Rollback: revert homelab#182 (restores `sha-8f4d817`),
      then the reprocess Job with `WORDSWORTH_REPROCESS_ONLY_OUTDATED=1`.
- [x] 2.2 Reprocess the pilot dossier, then the rest with `only_outdated`, at
      night; `reprocess_counts` show LOCATION/ORGANIZATION tokens removed.

      28 Dec 23:38 to 29 Dec 08:25 CET, three Jobs: `-a` (the 38 documents the
      five pilot questions retrieve; 38 re-anonymised, 0 failed, 14,129 s),
      `-b1` and `-b2` (the other 371, split by size and pinned to one API pod
      each; 185 + 185 re-anonymised, 1 failed, 28,811 s and 26,697 s). Over
      the 408 re-anonymised documents: `LOCATION` 8,088 -> 7,339 distinct
      tokens, `ORGANIZATION` 6,781 -> 6,470, `PERSON` 3,793 -> 3,763; every
      other type unchanged. The `PERSON` tokens that went are, in the documents
      checked, the detector's `PERSON` for a role with a body (`de minister
      van Binnenlandse Zaken en Koninkrijksrelaties`, `de staatssecretaris van
      Justitie en Veiligheid`); in two documents last re-anonymised on 26 Oct
      (before the particle-name rule of 3 Nov) one token went without a
      readable role, which fits that rule merging a split name and is not
      checked by value. The one failure, `969a5627`, is the same
      `waarde-overleefde-vervanging` (a LOCATION value of 20 characters) it
      already failed with on 26 Oct; it keeps its September text and stays
      outdated. `only_outdated` now selects that one document and nothing
      else (409 indexed, 1 outdated). 41 documents report
      `value-not-located` for their redacted PDF, the known category of #259.

- [x] 2.3 Pilot questions before and after, recorded in
      `docs/explanation/lessons-contextual-retrieval.md`.

      Before 28 Dec 20:55, after 29 Dec 00:10-03:49 CET, through the API pod.
      Question 3: the region names now reach the model (25 tokens down to 4 in
      the expected document), the 3B model still does not answer from the
      table. Questions 1 and 2 went from no grounded answer to a weak grounded
      one, 4 and 5 stay without one; search is unchanged.
