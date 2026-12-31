# Design

## The rule: match at least what was replaced

The anonymizer replaces a value wherever it stands. The locator has the stored
value, not the place. It is safe only if its pattern matches every text the
anonymizer can have replaced by that token; then every such place is painted
and the count is a second check. Where the pattern is narrower, the count can
be met by other places, and that is how two dates stayed visible. So each
pattern follows `normalization.RULES`, which decides what is one token.

Matching more than was replaced paints more: a date the detector missed in
another format is now boxed too. That is the harmless direction.

Known exception: a case pair that changes length (`ß`, `ss`).

## A date is not parsed with `date.fromisoformat`

It reads `20220605-3` as 5 June and ignores the rest. The first version of this
change used it and left the last two characters of such numbers visible in 7
documents, with the count met. The dry run caught it; the normalised form is
now matched in full, and a test holds the case.

## A token inside a value

The deterministic layer places its tokens first. An entity detected around one
is stored with the token inside it. Both were minted in the same run
(`neutralise_foreign_tokens` defuses any token in the source), so looking the
inner one up is no new road to another document's value: the result is only
ever a rectangle on this document's page. Its own box keeps a reveal within the
granted types. Its label is the token itself, because the numbered label is
made from tokens in the text and this one is not there.

The inner token's mapping can be absent: `pseudonym_registry.link` stores only
the mappings of tokens that are in the text. Then the document is refused.
Storing it would leave a clear value under encryption that no document is
linked to, and that a deletion would not remove. In the three documents this
concerns the mapping is there.

## Checked on the real documents

`build_box_map` of this change ran in the pod over all 408 indexed documents,
in memory. An independent check followed: the page text outside the boxes must
be a subsequence of the anonymised text without its tokens. That does not use
the patterns, so it also sees a value they miss.

| | Before | After |
|---|---|---|
| Documents without a map: map built | 0 of 51 | 51 of 51 |
| of those, usable by the render | | 50 |
| Existing maps: same or more boxes | | 357 of 357 (321 identical) |
| Text visible that was replaced | 2 of 357 | 0 of 408 |

## What stays blocked

- One document has glyphs whose box pdfium gives as 0.25 pt high, tight and
  loose. Where they stand is known, how high they are is not; the render keeps
  refusing (`DegenerateBoxError`). Two documents with an existing map have the
  same.
- One document fails before the box map, on
  `AnonymizationInvariantError[waarde-overleefde-vervanging]`.

## Rejected

- **Keep every spelling in the mapping store**: more clear values under
  encryption, a schema change, and it helps only after a reprocess.
- **Box by offset from an alignment of the two texts**: ambiguous where two
  tokens stand side by side; kept as the check, not as the source.
- **A looser count check**: shows values.
