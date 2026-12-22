# Design: console-share-service

The decisions are those of `console-share` (issues #417, #444), cut down to
what the service needs. Where this file is silent, `console-share/design.md`
is the reference for the later console change, not for this one. Find code by
name, not by line number: `db._COLUMNS` is in `db_migrations.py`.

## Decisions

- **No widening.** A share adds no way to a grant that `POST /grants` does not
  have; it may only narrow it: always a document scope, always an expiry,
  never the beheerder role, never a role that is switched off.
- **A share is a batch of grants.** `shares.share` calls `grants.issue_grant`
  once per document, so each grant gets its own `grant_issued` event, as if
  issued over the API. The grants are ordinary grants.
- **All or nothing.** One share is one transaction: the grants, their events
  and the `share_id` commit together or not at all. Everything that can
  refuse (validation, the index read) happens before the first row is written.
  The service does not commit; the caller owns the transaction.
- **No gate in the service.** The function does not know who the caller is
  beyond `actor`. The gate belongs to the routes (`console-share`). Rejected:
  checking `authorize_grant_issue` inside `shares.share`: it would be a second
  place for that decision, and the function is called with a session, not a
  request.

## Storage

`share_id` is a nullable `VARCHAR` on `grants`: `GrantRecord.share_id` in
`models.py` and `("grants", "share_id", "VARCHAR")` in `db_migrations._COLUMNS`,
the established list for columns added to an existing table.

No `shares` table: document deletion removes the grant rows of the document,
so a share holds one grant fewer and needs no change. No index: the reads by
share id scan `grants`, which holds thousands of rows at most, and `_COLUMNS`
adds columns only. Rejected: a `shares` table (a second thing to keep equal to
the grants).

Accepted: the scope a share was made from is not stored, and the key-lifecycle
events do not carry the share id (`grant_issued` has no such field).

`grants.py` is not changed. `shares.share` sets `share_id` on the rows it just
issued, in the same session, and raises when a row is not there (a store that
is not the Postgres one), rather than issue a share that cannot be revoked as
one.

## `shares.py`

```
share(session, store, key_audit, scope, recipient, *, ppl=None, role=None,
      expires_at, actor, index=None) -> Share
revoke(session, store, key_audit, share_id, actor) -> int
```

`listing` and `get` belong to the console pages and are not built here.

**Scope to documents.** `scope` is a kind (`document`, `topic`, `dossier`) and
an id. Live documents are those the console does not hide
(`console_data.hidden_condition` over `latest_state_subquery`):

- document: that document, if live;
- dossier: every live member of `dossier_documents`, by its own query, not
  `console_list.documents`, which stops at `CAP = 200`;
- topic: the entries of `index.documents_in(str(topic.dossier_id))` whose
  `topics` hold the topic id, intersected with the live members of that dossier
  in the database, so a stale index entry issues nothing. `documents_in` returns
  at most `limit` entries and does not say it cut off; if it returns exactly
  `limit` the share is refused, nothing issued. Rejected: sharing what was
  returned.

**Index down.** `SearchUnavailable` from `documents_in` is not caught; it is
raised before any grant. Document and dossier scopes do not read the index.

**Refused before any write**, each with its own message: empty recipient; both
or neither of `ppl` and `role`; `ppl` outside 0-3; unknown role; a role that is
switched off (`POST /grants` accepts it, but under `share-recipient-read` its
grants open nothing); the role `beheerder` (`caller_holds_role` counts any
active grant naming it, so a share would make its recipient someone who may
delete); `expires_at` missing, not timezone-aware or not in the future; an
unknown document, topic or dossier; a scope with no live document.

**Domain.** Each grant is issued on its document's own domain
(`pipeline.document_domain`); the default domain would reveal nothing on a
document of another domain. **Types.** `ppl` expands through `types_for_ppl`;
a role is stored by name with an empty type list.

**Messages.** A message names a document by `document <hash8>`, never by its
filename, which is not pseudonymised.

**Revoke.** `revoke` selects the share's active grant rows `with_for_update()`,
calls `grants.revoke_grant` for each and returns how many, in the caller's
transaction. The lock makes two revokes at once safe: the second waits, then
finds no active row. Already revoked grants are skipped, since `revoke_grant`
writes an event even when there was nothing to do. An unknown share id raises
a not-found error (the console turns it into 404). The actor is the caller.
The lock on `grants` rows comes before the key-lifecycle advisory lock (4772),
as every key-lifecycle writer already does.

**Sharing twice** issues new grants under a new share id; no de-duplication.

## Line counts

`shares.py` new, under 200; if scope selection does not fit, it moves to its
own module. `models.py` and `db_migrations.py`: one line each. Tests in new
files.
