# key-service-cutover-access

## Why

The third of the three builds split from `key-service-cutover-switch` after
the architect's FAIL on 7 Dec 2026 (#565; decision #610, Mark 17 Dec). The
architect found that the switch contradicted itself: grants and roles would
move to the service's management endpoints while reveal stayed in-process and
read wordsworth's own grant rows, so a grant made after the switch would be
invisible to reveal. #610's default settles it: grants, roles and group
mappings stay in wordsworth until reveal moves, and this change moves them
**with** reveal, never before it.

## What changes

- **Management endpoints in the key service** for roles, group mappings and
  grants (`design.md`), each change recorded in the service's key-lifecycle
  stream.
- **An access interface on wordsworth's side**, `AccessOperations`, separate
  from `KeyOperations`, with an in-process driver (today's
  `grants`/`roles`/`group_roles` code) and a service driver. wordsworth's
  grant and role routes and the console's role routes call it.
- **The copy of the authorisation tables**: `roles`, `group_roles` and
  `grants` join `wordsworth-cutover-copy` as a second table set, verified row
  for row, so the service starts from wordsworth's facts.
- **After this change, with the service driver, wordsworth's `roles`,
  `group_roles` and `grants` have no writer**: the drop change's open
  question ("which tables") is answered for them.

## Not in this change

- Reveal itself (the signed identity, the console forwarding it): reveal's
  own change after #524. This change is built together with it, never alone.

## Open questions

- **#524 (Mark): may reveal require a signed identity?** Default, from #524:
  yes, in its own change. This change is not built until reveal's change is
  proposed and merged; it then builds first, and the flip of both happens in
  one maintenance window.

## Depends on

`key-service-cutover-operations` (archived first), and reveal's change, which
does not exist yet (#524).
