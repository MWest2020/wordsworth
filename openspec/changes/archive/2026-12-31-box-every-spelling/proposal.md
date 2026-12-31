# box-every-spelling

## Why

Issue #259. In the pilot dossier 51 indexed documents have no box map (54 on
22 Dec 2026), so no redacted PDF. A count-only diagnostic in the pod on
31 Dec 2026 (database session read-only, no value printed) found what blocks
them. A document can have more than one cause.

| Cause | Documents | Types |
|---|---|---|
| The value runs on over a page break; the search looked per page | 26 | PERSON, LOCATION, ORGANIZATION, EMAIL, PHONE_NUMBER, DATE_TIME |
| The page writes the date in another format than the stored one | 24 | DATE_TIME |
| The value has another token inside it, so its stored form is on no page | 3 | EMAIL, ORGANIZATION |
| The value ends right against the value of another token | 1 | DATE_TIME |

The stored spelling differs because the mapping store keeps the first spelling
of a token, from whichever document came first, while the token is derived from
the normalised value: `13-01-2022` and `2022-01-13` are one token.

The same diagnostic found that the count check can pass for the wrong reason.
In 2 of the 357 documents that do have a box map, a date in another format was
left visible: the stored spelling occurred often enough elsewhere on the page
to make up the count. And reading the code showed a third gap: a token whose
mapping or key is gone was skipped, so its value would have been shown. No
document in production had that.

## What changes

- A value is located in every form its token stands for: a date in each
  numeric format the date rule reads as the same day, an accent composed or
  decomposed. Type by type this is the comparison normalisation makes.
- The document is searched as one text, so a value over a page break is found,
  with a box on each page.
- A token inside a value is looked up, and gets its own box under its own
  token. A grant for the outer type does not show it.
- A whole-word guard applies only at an edge of the value that is a word
  character.
- Every match is painted, overlapping ones too.
- A token without a readable value refuses the document (`value-not-located`).

## What does not change

- A value that cannot be located still refuses the whole document. No partial
  map, no approximate matching.
- The box map's format, the renderer and its version, tokens, stored text.
- Existing box maps stay as they are until their document is reprocessed.

## Open questions

None.
