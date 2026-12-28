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
- [ ] 2.1 Homelab digest bump (api + init-job), CI green, independent review.
- [ ] 2.2 Reprocess the pilot dossier, then the rest with `only_outdated`, at
      night; `reprocess_counts` show LOCATION/ORGANIZATION tokens removed.
- [ ] 2.3 Pilot questions before and after, recorded in
      `docs/explanation/lessons-contextual-retrieval.md`.
