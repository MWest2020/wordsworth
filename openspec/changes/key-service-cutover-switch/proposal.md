# key-service-cutover-switch (withdrawn)

## Why

This change is withdrawn. Nothing is built from it and nothing is archived
from it.

The architect failed it on 7 Dec 2026 (#565, run 20261207-093242-1058,
branch `habitat/architect/key-service-cutover-switch-20261207-093242-1058`):
three items the seam handed to it were missing (seal through the interface,
compensation per operation with the 429 policy, the deploy manifests), the
re-cut of `ReversibleAnonymizer` had no design, its two spec deltas
contradicted each other on grants, and ten tasks were several builds in one.
The architect proposed three builds; Mark decided on 17 Dec 2026 (#610):
"Doe wat de architect voorstelt, daar is hij voor."

## What changes

Nothing. Its spec deltas are removed and `.openspec.yaml` sets
`skip_specs: true`, so every requirement has one source. The work moves to
three changes, built in this order:

1. `key-service-cutover-copy`: the migration, its verification, the window
   record. Nothing switches.
2. `key-service-cutover-operations`: seal, the four callers, the box map,
   compensation and the 429 policy, the rollback copy, the manifest list.
3. `key-service-cutover-access`: the management endpoints and their callers,
   built together with reveal's change (#524).

Do not build this change.
