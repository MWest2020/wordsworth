# console-share-service

## Why

Split out of `console-share`. That change was built once and the builder ran
out at 194 turns and $14.43 without a verdict (#627). Its reason is unchanged,
in Mark's words of 2026-10-28: the key user wants to *"share with layered
anonymisation"*, and grants are per document, so sharing a dossier took 405
grants. This change carries the part with no page and no route in it: the
function that issues and revokes a share.

## What changes

- `grants.share_id`: a nullable column on the grant rows, with its migration.
  NULL for every grant issued over the API or the CLI.
- `shares.share`: issues one document-scoped grant per live document of a
  document, a topic or a dossier, through `grants.issue_grant`, under one share
  id, in one transaction, with every refusal before the first write.
- `shares.revoke`: revokes the active grants of one share, one revoke event
  each, with the rows locked so that two revokes at once write one event per
  grant.
- A topic share reads its members from the index; with the index down, or
  with a read that may be cut off, nothing is issued.

This is `console-share` tasks section 1 and nothing else.

## Not in this change

No console route, no page, no `Gate.allows`, no `grant-admin` gate on a share
route, no maintenance gate, no route-inventory row, no "Delen" link, no 403
text. Who may call `shares.share` is decided by the routes that call it, and
those are `console-share`. Nothing in this change can be reached by a caller
yet; it is a function and a column.

The "defaults PPL 0 and 30 days" task of `console-share` section 1 stays
there: it is proved by posting the form, and the form is not here. The
service takes `ppl` or `role` and a mandatory `expires_at` and picks neither.

## Depends on

- **`share-recipient-read`** is on main (#625). The service needs
  `shared_documents.neutral_label` from it for every refusal that names a document, the DOCUMENT-scope refusal included
  (a UUID is not a neutral name).

## Open questions

- **`console-share` is not narrowed here.** Its tasks section 1 and its
  `grants` delta now overlap this change. That change has to be amended to
  depend on this one and to drop the overlap before it is built again, or the
  two collide at archive. This change's requirements have their own names for
  that reason. The amendment is a separate `!propose`; nothing here does it.
- **Who the sharer is in the audit.** `shares.share` takes `actor` and passes
  it on; what a console caller's label is recorded as is `console-share`'s to
  show with a test.

## Out of scope

Everything in `console-share` beyond section 1; sending anything to the
recipient; new grant semantics (a share issues only per-document grants);
what a recipient may read (`share-recipient-read`).
