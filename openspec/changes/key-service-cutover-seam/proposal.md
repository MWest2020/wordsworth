# key-service-cutover-seam

## Why

`key-service-cutover` was split after the architect failed it twice (#559,
#561): "the change is several builds in one and a builder would have to
guess". This is the first of the builds, the seam only: the interface both
kinds of driver share, the choice of driver by configuration, and the tests
that prove both drivers behave the same. Nothing in it touches the switch or
the drop, and production behaviour does not change: the in-process drivers
stay the default and no route is rewired to the interface.

The plan it belongs to is ADR-0009 migration step 2: seam, then
`key-service-cutover-switch`, then `key-service-cutover-drop`.

## Why this change was cut down again

The builder ran out of budget on one session (183 turns, $14.37; the run
before it stopped at 207 turns, $14.95) with the seam finished and verified
and the rest not. So this change keeps what the builder finished and verified
(the `KeyOperations` interface, the in-process and service drivers, the
configuration wired into `serve.build_app`, and the contract tests across both
drivers) and everything else moves into a new follow-up change. The builder's
branch, `habitat/builder/key-service-cutover-seam-20261129-094620-747`, and
the build log
(`/home/agent/.local/state/ratatoskr/builds/wordsworth-key-service-cutover-seam-1795940114.log`)
show what was left undone.

## What changes

- **The seam.** One interface, `KeyOperations`, with three operations that
  wordsworth asks of a key authority: `pseudonymise(document_id, domain,
  items)`, `open_original(document_id, object_key, purpose)` and
  `delete_document(document_id)`. An in-process driver implements it on
  `Pseudonymizer`, `DurableKeyProvider`, `PostgresMappingStore`,
  `OriginalsStore` and the deletion helpers; a service driver implements it as
  calls to the key service's `/v1` routes. The service driver exposes no
  operation that returns key material or ciphertext. `KeyProvider` and
  `MappingStore` are not the shared interface. Reveal and seal are not in it.
  The exact signatures, exceptions and module names are in `design.md`.
- **A transaction contract** on the interface: the in-process driver works in
  the caller's session and leaves storing and linking the mapping rows to the
  caller (`pseudonym_registry.link`), as today; the service driver commits in
  the key service before it answers and does not roll back with the caller.
- **Driver selection by configuration**: `WORDSWORTH_KEY_OPERATIONS`
  (`inprocess`, the default, or `service`), plus `WORDSWORTH_KEY_SERVICE_URL`,
  `WORDSWORTH_KEY_SERVICE_TOKEN` and `WORDSWORTH_KEY_SERVICE_TIMEOUT` for the
  service driver, checked by `serve.build_app` at startup. An unknown value
  refuses to start. `service` also refuses to start while no caller is wired
  to the interface (all of this change), with a message that names
  `key-service-cutover-switch`.
- **Contract tests** run the same module against both drivers and list the
  differences they do not compare; they are the proof that the later switch
  changes no behaviour.

## Moved to a follow-up change

These were in this change before the cut and are not any more. None of it is
a requirement here. The follow-up change is proposed separately; its name is
not decided (open question below). Its source text is the previous
`design.md` and `tasks.md` of this change (git history up to commit
`6e174f0`, "openspec: amend key-service-cutover-seam (#574)"), and the
builder's branch holds partial code for it.

- **The pin test**: tokens are the same only while the key vault is the same.
  The builder wrote `tests/test_key_operations_pin.py` and it passed, but it
  is not part of the four things kept. The contract module therefore does not
  compare tokens across drivers.
- **Maintenance mode** (the write-pause), all of it: `maintenance.py`, the
  `wordsworth-maintenance` command and its state in the key-lifecycle stream,
  the HTTP gate on the 17 routes (the builder rewired 13 of them in `api.py`
  and left the four console role writes), the gate in the six writers outside
  a route (`reprocess`, `backfill_pseudonyms`, `ingest_corpus`,
  `ingest_manifest`, `delete_cli`, `seal_originals`: undone), and its tests.
  The builder wrote `maintenance.py`, `maintenance_cli.py`, the entry point
  and their tests, and partly `read_gate.py`, `api.py` and
  `tests/route_rows.py`; none is kept here.
- **Docs for the moved parts**: `docs/reference/cli.md`,
  `docs/reference/ingest.md`, `docs/how-to/grants.md` and
  `docs/how-to/deleting-documents.md`.

## Not in this change

The switch of any operation to the service, rewiring any existing caller
(pipeline, reprocess, deletion, PDF routes) to the interface, sealing through
the interface, the migration and its verification, ordering and compensation
when a caller's own write fails after a service operation committed, the
management endpoints, the box-map change, reveal, deploy manifests for the
service token, and the drop of the old tables. Each belongs to
`key-service-cutover-switch` or `key-service-cutover-drop`. Maintenance mode
and the pin belong to the follow-up above.

## Done before this build (not tasks)

- **The parent's duplicate requirements are gone.** An earlier amend deleted
  every spec delta of the withdrawn `key-service-cutover` and marked the
  parent `skip_specs: true` so `openspec validate --strict` still passes.
  Each requirement has one source: the seam, the switch or the drop.
- **The roadmap** (parts 2a to 2d and 3 done with evidence, the cutover item
  naming the three builds) was updated by #573.

## Findings from the failed build that this change takes up

| Finding (builder, 2026-11-29) | Where it lands |
|---|---|
| The full existing test suite was not re-run after the last edits | `tasks.md` §4: the full suite is run, and which tests skipped is checked |
| `tasks.md` and `design.md` disagreed on where the maintenance constants live | Gone with maintenance mode; the follow-up decides it once |
| A scratch database and files in `/tmp` were left behind | Not part of the change; `tasks.md` §4 says the proof runs against a private database named in the run report |

## Open questions

- What is the follow-up change called, and does its build keep the pin test
  next to maintenance mode or with the switch? Until it is proposed, neither
  the pin nor maintenance mode has a requirement.

## Depends on

`key-service-skeleton`, `key-service-pseudonymise`, `key-service-originals`,
`key-service-open-limits`, `key-service-delete`, `key-service-reveal` (all
archived).
