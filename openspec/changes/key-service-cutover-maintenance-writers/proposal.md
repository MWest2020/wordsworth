# key-service-cutover-maintenance-writers

## Why

Split out of `key-service-cutover-maintenance` (#576) on 29 Nov 2026. The first
builder run on that change failed on size, not on a defect: "It ran out of
turns and budget after tasks 1–3 (state, CLI and the HTTP gate on 17 routes)"
(215 turns, $14.88). odin's proposal in the channel was to "split the change so
each build fits": `key-service-cutover-maintenance` keeps the state, the
command and the HTTP gate, and this change takes "the writers outside a
route" (old §3), the docs that go with maintenance mode (old §4) and the
roadmap item (old §5).

The reason for the writers is unchanged from #564: a pause that covers only
the 17 routes leaves the command-line and module writers free to write key
state while the switch's migration copies it. The copy would be inconsistent.
So the same check that guards the routes has to guard them.

## What changes

- **`maintenance.refuse_if_on_factory(session_factory)`**, called at the
  start-of-run and per-unit points of six writers: `reprocess.py`,
  `backfill_pseudonyms.py`, `ingest_corpus.py`, `ingest_manifest.py`,
  `delete_cli.py` and `seal_originals.py`. Each CLI `main` turns
  `MaintenanceOn` into the message on stderr and exit 75. A `--dry-run`
  still reports. One test per writer proves it.
- **Docs** that describe maintenance mode and the 17-route and writer
  behaviour: `docs/reference/architecture.md`, `docs/how-to/key-service.md`,
  `docs/reference/cli.md`, `docs/reference/ingest.md`,
  `docs/how-to/grants.md`, `docs/how-to/deleting-documents.md`.
- **The roadmap item** "wordsworth cut over to the key service, verified" in
  `docs/reference/roadmap.yml` records that maintenance mode is built. It
  stays `open`.

No decision is new. The table of call sites, the exit code and the
exclusions were settled on #564 and are in the design of
`key-service-cutover-maintenance`; `design.md` here restates only what this
build needs.

## Builds on

`key-service-cutover-maintenance` (`maintenance.refuse_if_on`,
`MaintenanceOn`, the state in `key_lifecycle_events`, the command, the HTTP
gate and the 17 routes) and its gate part (`read_gate.MaintenanceGate`). This
change does not start before both are merged: `refuse_if_on_factory` wraps
`refuse_if_on`, and the docs describe the gate.

## Not in this change

The state, the command and the HTTP gate (`key-service-cutover-maintenance`),
turning maintenance on for a migration, waiting for in-flight writes, the
migration itself (`key-service-cutover-switch`), and the seam's interface.

## Open questions

- **Name of the gate part.** The channel says this change builds on "the
  maintenance and -gate changes". No change called `-gate` exists in
  `openspec/changes/`; after the amend, `key-service-cutover-maintenance` holds
  sections 1–2 (state, command and HTTP gate). Until the gate part has a name
  of its own, "builds on" here means that change. If odin splits the gate off
  under a separate id, this change's dependency line is updated to name it.
- **Where the rest of the old §3 onward went.** The channel says old §0 (check
  of part 1) is not named here. This change takes only §3, §4 and §5 of the
  old `tasks.md`. If §0 is still wanted for the build of the remaining part,
  that is for the amended maintenance change, not this one.
