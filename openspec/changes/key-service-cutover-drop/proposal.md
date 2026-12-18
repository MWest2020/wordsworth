# key-service-cutover-drop

## Why

Split from `key-service-cutover` (amended after the architect's FAIL on #559,
where the change was "several builds in one"): the drop only. It is the one
step of the cutover that cannot be undone, so it is its own change, last, and
gated.

Decided in the channel: "The old tables are dropped by a separate command, only
after a verification window that defaults to 7 days", and "the drop of the old
tables comes after the 7-day window and needs Mark's go-ahead when the time
comes."

## What changes

- A separate command drops the old key, mapping and grant tables from
  wordsworth's database. It refuses inside the verification window
  (configurable, default 7 days).
- After the drop, wordsworth's database user can read no key, mapping or grant
  table (gone or revoked).
- The docs for the command and the point of no return.

## Depends on

- `key-service-cutover-copy`, `key-service-cutover-operations` and
  `key-service-cutover-access`, archived (the withdrawn
  `key-service-cutover-switch` was split into these on 17 Dec 2026, #610), and
  the verification window having run out (default 7 days, measured from
  wordsworth's latest `cutover_copied` key-lifecycle event, which
  `key-service-cutover-copy` writes).
- Mark's go-ahead, before this change is built and before the command is run.
- Reveal switched to the service. `key-service-cutover` records that the
  in-process reveal needs the key vault and mappings, so the drop cannot run
  while reveal is in-process.

## Open questions

- **Mark's go-ahead (not given).** Default: this change is not built and the
  command is not run.
- **Reveal's switch (#524, Mark).** Whether reveal needs a signed identity and
  whether the console can forward one is undecided. Until reveal is switched
  this change cannot be applied. Default: not built.
- **Which tables exactly, and drop versus revoke.** The channel says "the old
  tables". What was copied is now named: `key_vault`, `pii_mappings`,
  `document_keys` and `document_pseudonyms` (`key-service-cutover-copy`), and
  `roles`, `group_roles` and `grants` (`key-service-cutover-access`). The
  choice between dropping and revoking is still open.
- **`key-service-cutover` no longer carries the drop.** Its spec deltas,
  including the scenario "After the window nothing sensitive is left behind",
  were deleted on 2026-11-29 in the amend of `key-service-cutover-seam`
  (#564). This change's own requirements are the only source for the drop.
