# key-service-cutover-seam-callers (withdrawn)

## Why

This change is withdrawn. Nothing is built from it and nothing is archived
from it.

It was written on 29 Nov (#575, PR #577) as the remainder of
`key-service-cutover-seam` after that builder ran out of budget, starting from
the builder's branch `habitat/builder/key-service-cutover-seam-20261129-094620-747`
and pointing at the maintenance sections of the seam's `design.md`. In parallel
the same failure was answered by a split along the seam/maintenance line
(PR #578): maintenance mode, with its whole design, moved to
`key-service-cutover-maintenance` (#576), and the seam was rebuilt from `main`
without it (#564: architect, builder, reviewer and security all PASS on 29 Nov).

So the sections this change points at are no longer in the seam's design, the
branch it starts from is superseded, and its two requirements duplicate the
one requirement of `key-service-cutover-maintenance`. Keeping it would give
the same requirement two sources.

## What changes

Nothing. Its spec deltas are removed and `.openspec.yaml` sets
`skip_specs: true`. The work it named lives in:

- `key-service-cutover-maintenance` (#576): the HTTP gate on all 17 routes,
  the console role writes included, the writers outside a route, their tests,
  docs and roadmap line;
- `key-service-cutover-switch` (#565): moving callers onto `KeyOperations`
  and the switch itself, as this change's own open question already
  defaulted.

Do not build this change.
