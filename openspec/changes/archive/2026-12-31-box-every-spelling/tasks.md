# Tasks: box-every-spelling

## 1. Build
- [x] 1.1 `locate_patterns.py`: one pattern per value, following its
      normalisation rule.
- [x] 1.2 `pdf_boxes.py`: one text over all pages; every match painted.
- [x] 1.3 `pdf_redaction.py`: values of tokens inside values; a token without
      a value refuses.

## 2. Tests (synthetic values only)
- [x] 2.1 `tests/test_box_every_spelling.py`: each cause, on the text of the
      rendered PDF, and each case that must stay refused.
- [x] 2.2 `tests/test_box_every_spelling_db.py`: a lost mapping refuses, a
      token inside a value is boxed, through `compute_box_map`.

## 3. Verify
- [x] 3.1 Dry run in the pod over the 408 indexed documents (design.md).
- [x] 3.2 After the deploy and Mark's word: reprocess the documents without a
      map and the two with a visible date; counts on #259.
      31 Dec 2026, homelab#192: 51 of 51 re-anonymised (2, then 49), 0 skipped,
      0 retryable, 0 failed, no problems; no token count changed.
