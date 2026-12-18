# Tasks

Prerequisite: `key-service-cutover-operations` is archived, and reveal's
change (#524) is merged. Stop if either is missing: building this alone
reopens the contradiction in `design.md`.

- [ ] The service's management endpoints. Proved by: a test per endpoint,
      including the key-lifecycle event and a refusal without the service
      token.
- [ ] `AccessOperations` with both drivers, and every caller moved. Proved
      by: a test per caller (route and console) with each driver.
- [ ] The `access` table set in `wordsworth-cutover-copy`. Proved by: a copy
      test and an injected mismatch, including a differing `beheerder` row.
- [ ] A grant issued through the service driver is honoured by the service's
      reveal. Proved by: a two-database test.
- [ ] Docs in the same PR: `docs/reference/key-service-api.md` (the
      endpoints), `docs/how-to/key-service.md`, `docs/how-to/grants.md`,
      `docs/how-to/roles.md`, `docs/reference/cli.md`. Proved by: the CI docs
      check.
