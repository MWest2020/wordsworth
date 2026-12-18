# Design

## Choices

- **A separate command, not a step of the migration.** The migration and the
  switch are reversible by configuration; the drop is not. Keeping it apart
  means nobody drops tables by running the cutover.
- **The window is enforced by the command.** It refuses inside the window
  (configurable, default 7 days) and says how long is left. The window is
  measured from wordsworth's latest `cutover_copied` key-lifecycle event,
  written by `key-service-cutover-copy`.
- **Last.** Order: seam, maintenance, copy, operations, access with reveal,
  drop.
- **Gated by a person.** Mark's go-ahead comes before the build and before the
  run. Waiting for the window alone is not enough.

## Rejected alternatives

- **Dropping at the end of the migration.** Rollback to the in-process drivers
  would be impossible.
- **A timer that drops once the window passes.** A destructive action nobody
  decided on the day.
- **A flag that overrides the window.** The window is the safety; an override
  is a way round it.

## Not decided

Drop versus revoke: see the open questions in `proposal.md`. Nothing here is a
requirement for it.
