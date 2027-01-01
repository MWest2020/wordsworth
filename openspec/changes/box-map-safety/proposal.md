# box-map-safety

## Why

The independent review of `box-every-spelling` (#666) found two ways in which an
anonymised PDF can show a value that was replaced in the text. Both existed
before that change, and both were reproduced with synthetic documents.

1. **A refused recompute leaves the old map in service (#668).** When a run
   cannot locate a value it writes `value-not-located` and stores no map, but the
   map of an earlier run stays. `box_map_status` compares the detection lists and
   not the texts, so that map counts as current. The value the later run found
   has no box in it and is served in clear.
2. **BSN and POSTCODE are looked for in the stored spelling (#669).**
   `1234.56.782` and `123456782` are one token, and so are `1234 ab` and
   `1234 AB`. The mapping store keeps the first spelling. If that one also stands
   on the page undetected, the count check is met by it and the spelling that was
   replaced stays visible. The same holds for a value with `ß` or `ss`.

## What changes

- A refusal removes the document's box map, in the transaction that writes the
  `value-not-located` record. The anonymised PDF and the reveal PDF then answer
  409 until a later run locates every value.
- A BSN is located with any dots, dashes or whitespace between its digits, and
  with or without the zeros that pad it to nine.
- A postcode is located in any case, with any whitespace.
- A value that changes length when its case is folded is refused. So is a value
  that the page also spells in such a way, whatever the count says.

## Not in this change

- No reprocess. A map that exists is recomputed only by a later run.
- `reveal.pdf` and a stale lists hash: #438, change
  `reveal-pdf-refuses-stale-box-map`.
- Boxing `ß` for `ss` instead of refusing it. It would need a map from folded
  text back to characters on the page, for a case the pilot does not have.

## Impact

`pdf_redaction.py`, `pdf_boxes.py`, `locate_patterns.py`; spec `pdf-redaction`.
No schema, API or configuration change. Rolling back is putting the old image
back: map format and renderer are the same.
