# Tasks: box-map-safety

## 1. Build
- [x] 1.1 `pdf_redaction.py`: a refusal removes the earlier map in the same
      transaction (#668).
- [x] 1.2 `locate_patterns.py`: BSN separators and padding, POSTCODE in any case
      (#669).
- [x] 1.3 `locate_patterns.py`, `pdf_boxes.py`: refuse a value whose length
      changes when its case is folded, in the store or on the page (#669).

## 2. Tests (synthetic values only)
- [x] 2.1 `tests/test_box_map_refusal_db.py`, on Postgres: a map, then a refusing
      run; no servable map, 409 from the route, one transaction.
- [x] 2.2 `tests/test_box_same_token.py`: each spelling, on the text of the
      rendered PDF, with the stored spelling also on the page; `ß`/`ss` refused.

## 3. Verify
- [x] 3.1 Read-only dry run over the production documents, counts only.
      1 Jan 2027, in the api pod, in memory: 409 compared, 409 with the same
      boxes as the deployed code, 0 newly refused; 0 maps kept after a refusal.
- [x] 3.2 After the deploy and Mark's word: the api runs the new image and the
      anonymised PDFs still answer as before; then archive.
      1 Jan 2027, homelab#197 after Mark's word ("Top live"): both pods on
      `sha-6f2c3bc`, 0 restarts; `cli` reads, a key on no list gets 403, an
      anonymised PDF answers 200.
