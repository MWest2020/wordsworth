# refuse-before-the-body-is-read

## Why

Issue #529, from the review of #528 (availability only, Low). FastAPI parses a
request body before it resolves dependencies. A caller without the right was
refused, but only after his whole upload was received and spooled. The issue
names `POST /datasets/pseudonymize` and, as the same class, the console's form
routes and the JSON routes.

Measured on main (`f282264`, 2026-12-30), counting reads at the ASGI boundary
for every writing route the inventory says refuses a caller:

- `POST /datasets/pseudonymize` already refuses unread. #584 (2026-12-01, the
  maintenance gate) moved it to `GateFirst` for its own reason. No test held
  it, and `docs/how-to/api-auth.md` still said the opposite.
- 14 routes still read the body first: `POST /documents/{id}/feedback`,
  `PATCH /topics/{id}`, the four role writes, `POST /grants`, and seven console
  forms (topics, topic label, combinations, roles, role switch, group role and
  its removal). The form routes take multipart, so a file sent to them is
  spooled like the dataset upload was.

The spec allows part of this: "A corpus-read refusal comes before the lookup"
says a body that is not JSON MAY be answered 422 first. That exception only
described the parsing order, and goes.

## What changes

- Every route that refuses a caller by who he is refuses before the body is
  read. The 14 routes declare their gate and use `GateFirst`, through one
  helper, `read_gate.before_body`. The grant-issue check moves from the body of
  the role, group-role and grant writes to a declared gate.
- A caller without the right who sends a malformed or incomplete body now gets
  403 where he got 422. A caller with the right still gets the 422.
- The test takes its routes from the route inventory, so a new writing route is
  held to this without anybody adding it.

## What does not change

- Who may do what: the same gates on the same lists, the same details.
- During maintenance the role, grant and console role writes still answer 503
  before the caller's 403, as decided in
  `key-service-cutover-maintenance-gate-routes`. The maintenance gate reads no
  body either.
- 401 for no key, and everything with authentication or the read list off.

## Out of scope

- `POST /console/login` (open: the body is the key) and the two reveal routes
  (the body names the grant that decides) have to read their body first.
- A cap on body size at the ingress, the issue's second option. It is what would
  bound those three, and a homelab change.
