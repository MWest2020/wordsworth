# key-service-cutover-maintenance-writers

## Why

Split out of `key-service-cutover-maintenance` (#576) on 29 Nov 2026. The first
builder run on that change failed on size, not on a defect: "It ran out of
turns and budget after tasks 1–3 (state, CLI and the HTTP gate on 17 routes)"
(215 turns, $14.88). odin's proposal in the channel was to "split the change so
each build fits": `key-service-cutover-maintenance` keeps the state, the
command and the HTTP gate, and this change takes "the writers outside a
route" (old §3), the docs that go with maintenance mode (old §4) and the
roadmap item (old §5). The HTTP gate was later split off again as
`key-service-cutover-maintenance-gate`.

The reason for the writers is unchanged from #564: a pause that covers only
the 17 routes leaves the command-line and module writers free to write key
state while the switch's migration copies it. The copy would be inconsistent.
So the same check that guards the routes has to guard them.

## What changes

- **`maintenance.refuse_if_on_factory(session_factory)`**, called at the
  start-of-run and per-unit points of six writers: `reprocess.py`,
  `backfill_pseudonyms.py`, `ingest_corpus.py`, `ingest_manifest.py`,
  `delete_cli.py` and `seal_originals.py`.
- **The command-line writers exit 75.** Five writer modules sit behind four
  commands (`ingest_manifest.py` is reached through `wordsworth-ingest
  --manifest`). The `main` of `wordsworth-backfill-pseudonyms`,
  `wordsworth-ingest`, `wordsworth-delete` and `wordsworth-seal-originals` turns
  `MaintenanceOn` into the message on stderr and exit 75. A `--dry-run` still
  reports.
- **Reprocessing has no command and no exit code.** `reprocess.py` has no
  `main`; it runs only inside `POST /reprocess`. It raises `MaintenanceOn`,
  and the app-level handler of `key-service-cutover-maintenance-gate` answers
  503 with `Retry-After: 60`.
- **Docs**, as additive edits to what the earlier changes wrote (see
  `design.md` "Docs"): `docs/reference/architecture.md`,
  `docs/how-to/key-service.md`, `docs/reference/cli.md`,
  `docs/reference/ingest.md`, `docs/how-to/grants.md`,
  `docs/how-to/deleting-documents.md`, `docs/how-to/originals-encryption.md`,
  `docs/how-to/roles.md`.
- **The roadmap item** "wordsworth cut over to the key service, verified" in
  `docs/reference/roadmap.yml` records that maintenance mode is built (gate
  and writers). It stays `open`.

No decision is new. The table of call sites, the exit code and the
exclusions were settled on #564; `design.md` here restates all a builder
needs.

## Builds on, in this order

1. `key-service-cutover-maintenance` (#576): **merged** (PR #590). It gives
   `maintenance.refuse_if_on`, `MaintenanceOn`, `switch_on`/`switch_off` and
   the `wordsworth-maintenance` section of `docs/reference/cli.md`.
2. `key-service-cutover-maintenance-gate` (#584): the gate on the three upload
   routes, the app-level `MaintenanceOn` -> 503 handler that reprocessing
   relies on (without it a refusal inside `POST /reprocess` would be a 500),
   the `## Maintenance mode` section of `docs/reference/architecture.md` and
   the corrected sentence in the `wordsworth-maintenance` section of `cli.md`.
3. `key-service-cutover-maintenance-gate-routes`: the gate on the other 14
   routes; the architecture section then lists all 17.

**This change builds only after all three are merged.** If
`src/wordsworth/read_gate_maintenance.py`, the `MaintenanceOn` exception
handler in `api.py`, or the console role writes' gate is not on `main`, stop
and report blocked; do not build the gate here.

## Amended after the architect failed it

The architect (#585, 29 Nov) found the change in scope but not buildable
then, for one blocker and three contradictions, all settled here:

- **Blocker:** the prerequisites were proposals, not code. The state and
  command are now on `main` (#590); the gate (now split in two changes) is
  the remaining prerequisite, named above with the order.
- **Exit 75 and reprocessing:** the spec put reprocessing under "exit 75",
  but it has no `main`. The requirement now gives exit 75 to the four
  commands (five writer modules) only, and the 503 to reprocessing.
- **Docs that the earlier changes own:** the docs tasks are now additive
  edits to the sections the earlier changes write, and name the sentence to
  replace.
- **`reprocess.py` at 195 lines:** the change now fixes the line budget
  (at most three lines added, no split).

## Not in this change

The state, the command (`key-service-cutover-maintenance`), the HTTP gate
(`key-service-cutover-maintenance-gate`), turning maintenance on for a
migration, waiting for in-flight writes, the migration itself
(`key-service-cutover-switch`), and the seam's interface.
