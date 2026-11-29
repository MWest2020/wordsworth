# Design

No new design. Every name, signature, status code, route and path is in
`openspec/changes/key-service-cutover-seam/design.md`, which stays the single
source; read these sections of it:

- "Maintenance mode": "The refusal", "What pauses: 17 routes", "How the HTTP
  gate works", "Writers outside a route", "In flight", "Deletion is paused".
- "Tests", for the fixtures the gate and writer tests reuse.

This file records only the choices of the split.

## Where the line is

The line is the builder's own report on its branch: state, command, interface,
drivers, configuration, contract and pin tests are done; the rest of
the HTTP gate, the writers, the docs and the roadmap are not. The one decision
is to cut by what is built, not by theme, so the next builder never rebuilds
finished work.

## Start from the builder's branch

The remaining work is on top of
`habitat/builder/key-service-cutover-seam-20261129-094620-747`, not on `main`:
`main` holds none of the seam's code. If that branch is not what the next build
starts from, this change cannot be built and the seam has to be rebuilt first.
That is the stated dependency, "built first".

## Re-run before extending

The 13 rewired routes in `api.py` were never checked against
`tests/test_route_inventory.py` (registration count, `registration_mismatch`)
or the wider API and console suites. The first task runs them. A failure there
is fixed before the console routes are added, because the console routes use
the same pattern.

## The requirements are narrower than the seam's

The seam's spec has one broad maintenance requirement. This change's spec adds
three narrower requirements with their own titles (the console role writes, the
command-line writers, the paused-route inventory), so that archiving both does
not give one requirement two sources, the fault the withdrawn parent had.
Rejected: restating the broad requirement here (two sources); a MODIFIED
requirement (the seam's is not in `openspec/specs/` until it is archived, so
there is nothing to modify).

## Rejected

- **Folding callers or the switch into the remainder.** The seam's proposal
  excludes them and `key-service-cutover-switch` owns them. See the open
  question in the proposal.
- **Rebuilding the whole seam in a bigger budget.** Most of it is built and
  test-verified; the failure was the size of one run, not the design.
- **Splitting the remainder further.** The four tasks groups are small next to
  what is done; docs and roadmap travel with the code they describe.
