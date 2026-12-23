# console-share

## Why

Mark, 2026-10-28: the key user wants to *"share with layered
anonymisation"*. Today the console can't issue a grant (document page: "De
console mag er zelf geen uitgeven"), so sharing means the API or the CLI, and
grants are per document: sharing a dossier took 405 grants. The review (docs/explanation/review-key-user-2026-10-28.md)
puts a share flow in the console, behind the same issuer gate.

## What changes

- A "Delen" action on a document, a topic and a dossier: choose a recipient
  (the name he logs in under, matched exactly), a level (PPL 0–3) or a role,
  and an expiry.
- The console issues the grants through the same function and the same gate as
  `POST /grants`. The gate is exactly `auth.authorize_grant_issue`: the issuer
  labels, and nobody else. For a topic or a dossier it issues one grant per
  live document and reports how many.
- A share is the set of grants one "Delen" issued, held together by a
  `share_id` on the grant rows. It is a snapshot: a document that joins the
  dossier or topic later is not shared.
- The result page lists what the recipient can open: per document the console
  page and, where a box map exists, the redacted PDF; and it says that reveals
  need the recipient's own login.
- Revoking a share revokes its grants in one step. A page lists the shares so
  a share can be found again.
- The share pages and messages name a document by "document" and the first
  eight characters of its content hash, never by its filename: a filename is
  not pseudonymised, and the result page is what a sharer passes on.

## Depends on

- **`console-share-service`.** The share and revoke logic (the `share_id`
  column, `shares.share`, `shares.revoke`, scope selection, all-or-nothing,
  the refusals before a write) is that change. This one is the console on top
  of it and is built after it is on main.

- **`share-recipient-read` (#439).** Without it every link on the result page
  answers 403 for the recipient: reading is decided by the corpus-read list,
  not by grants, and a grant at PPL 0 carries no types. This change is built
  after that one is on main, and one of its tests opens a result link as the
  recipient.
- **#437** (closed). Every form POST under the console was refused in a real
  browser (a null Origin under the no-referrer policy). Fixed; the share form
  and the revoke button are walked in a browser.
- **#442 is a deploy gate for logins, not for this build.** A share is how a
  caller who is not a corpus reader comes to hold a reason to log in. No such
  caller gets a key or a login before #442's production rollout (6.1, 6.3) is
  recorded. The routes it named (search, ask, export) are gated on main.

(The backticked ids above are the parents for the factory's chain; the rest
of this section is prose without code spans on purpose.)

## Amended 2026-11-13, after checking the code

- "Only `beheerder` or an issuer label may share" contradicted "the same gate
  as `POST /grants`": that gate is the issuer labels only
  (`auth.authorize_grant_issue`, called by `_guard_grant_admin`,
  `api.py:449`). `beheerder` is in the delete gate (`authorize_delete`), not in
  the grant gate. Decision: issue #417 (M3, `waiting-on-mark`), on its default:
  issuer labels only; "or beheerder" is gone from proposal, design, tasks and
  spec. If Mark answers otherwise, that is a change to the grant gate itself,
  for the API as well, and not a console exception.
- The recipient could not open the links (issue #416, M2): now the dependency
  above.
- Storage of the share id, the module the code lands in, and what sharing a
  topic does when the index is down were not stated; design.md states them.

## Amended 2026-12-22

The read and admin checks became declared gates with a route inventory
(#485), writes pause under the maintenance gate (#584), and #437 is closed.
design.md "Amended 2026-12-22" places the guard (`gates.grant_admin`, one new
`Gate.allows`), the maintenance gate on the two POSTs, and the five inventory
rows. The decisions do not change.

## Amended 2026-12-22, split

The builder for this change stopped at 194 turns and $14.43 without a verdict
(wordsworth#627); the architect had passed it. The change was too big for one
run, so it is narrowed to the console layer: the gate and maintenance pause,
the form, list, result page and revoke routes, the no-value-in-messages rule,
the issuer refusal page, the docs and the local check. The service half moved
to `console-share-service`. The decisions do not change. The builder's failure
is a size problem, not a finding against the design; no separate finding was
named, so none is folded into tasks.md.

## Amended 2026-12-23, after the architect's FAIL

The service half is on main and archived, so this change no longer carries a
grants delta; what only the console guarantees is in its console delta. It
builds the two reads the service left to the console pages (listing the shares
and getting one), resolves the grant store in one place, and tests an
unreachable index and a missing index as two paths. The decisions do not
change. The change is not split again.

Open question: the design says what posting a topic share shows when the index
cannot be reached, not what opening the topic share form shows then, although
the form states the number of live documents, which for a topic is read from
the index.

## Out of scope

Sending mail or messages to the recipient; new grant semantics (a grant stays
per document or global, and a share issues only per-document grants); external
recipients without a login; what a recipient may read (`share-recipient-read`).
