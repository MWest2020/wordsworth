# Design: console-share

## Amended 2026-12-23, after the architect's FAIL

The service is on main and archived. No decision changes. Where this section
and the text below disagree, this section wins.

1. **No grants delta.** `console-share-service` archived the share
   requirements into `openspec/specs/grants/spec.md`. This change adds console
   requirements only; what only the console guarantees (PPL 0 and 30 days by
   default, issuer-only share and revoke, no role that gives the right) is in
   its console delta.
2. **The two reads are built here.** The service left out `listing` and `get`
   because they belong to the console pages. They go in a new module,
   `share_reads.py`, under 200 lines; `shares.py` is not changed:

   ```
   listing(session) -> list[dict]
   get(session, share_id) -> Share | None
   ```

   Both only read `grants` rows with a `share_id`: no lock, no write, no
   commit. Recipient, sharer (`actor`), dates, level or role and status are
   columns of those rows. `get` returns `None` for an unknown share id, which
   the page answers with 404; `shares.ShareNotFound` from a revoke is the same
   404. Rejected: adding the reads to `shares.py` (the service's file stays as
   built and reviewed); querying from `console_share.py` (the page module
   would not stay under 200 lines).
3. **One way to the grant store.** `api.py` gets one helper that resolves the
   grant store for a session (factory, else the injected store). The console
   mount and the API routes both use it. It has to be defined before the
   console mount: today `_grant_store` sits inside the grant-admin block,
   after it. Rejected: a second copy of that choice for the console.
4. **Two refusals that look alike.** An unreachable index raises
   `SearchUnavailable`, which `shares.share` does not catch: the console's 503
   page. No index configured is a `share_scope.ScopeError` that `shares.share`
   re-raises as `ShareError`: an ordinary refusal, not that page. Each is
   tested on its own.
5. **One run.** If the build gets long, it is finished; the change is not
   split again.

## Amended 2026-12-22, split: the service moved out

This change is the console layer. The sections "Storage", "`shares.py`"
(scope to documents, index down, refusals before a write, domain, types,
revoke, sharing twice) describe the contract of `console-share-service`, which
owns them and is built first. They stay below as the interface this layer
calls; this change does not implement or alter them. Rejected: one change
built in one run (it ran out at 194 turns); a cut between page modules (the
gate and the pages share one `may_issue` decision and would be built twice).

## Amended 2026-12-22: the code moved since `8bbbcec`

Written against `8bbbcec` (13 Nov). Since then the read and admin checks are
declared gates (`read_gate.py`, #485) with a route inventory
(`tests/route_rows.py`), writes pause under the maintenance gate (#584), and
`share-recipient-read` was amended to a declared gate `document-read`. Where
this section and the text below disagree, **this section wins**; the
decisions (#417, #444) do not change.

1. **The guard.** `_guard_grant_admin` in `api.py` is now
   `gates.grant_admin`, a `read_gate.Gate` named `grant-admin` that calls
   `authorize_grant_issue` and nothing else. The console receives it as
   `admin_guard` (`_mag_beheren`), as before. `_may_issue(request) -> bool`
   is not a second function in `api.py`: `read_gate.Gate` gains one method,
   `allows(request) -> bool` (the caller from `request.state`, the same
   `allowed` callable), and `__call__` becomes "raise 403 unless
   `allows`". The console's "Delen" link asks `gates.grant_admin.allows`;
   the share routes call `gates.grant_admin`. One decision, asked twice.
2. **Maintenance.** Issuing and revoking a share write grant rows and
   key-lifecycle events, as `POST /grants` and `POST /grants/{id}/revoke` do,
   and those declare `gates.maintenance`. `POST /console/share` and
   `POST /console/shares/{share_id}/revoke` therefore declare the
   maintenance gate the way `console_roles.py` does for its POSTs
   (`dependencies=[Depends(maintenance)]`,
   `route_class_override=read_gate.GateFirst`, only when `maintenance` is
   not `None`): while maintenance is on they answer 503 and issue or revoke
   nothing. The three GET routes do not.
3. **The route inventory** gets five rows in the same PR, all policy
   `grant-admin`, `declared=False` (console routes are body-guarded):
   `GET /console/share`, `POST /console/share` (`paused=True`),
   `GET /console/shares`, `GET /console/shares/{share_id}`,
   `POST /console/shares/{share_id}/revoke` (`paused=True`).
   `registration_mismatch` stays 0.
4. **Moved code.** `db._COLUMNS` is in `db_migrations.py` now (the column line
   goes there). The 403 handler is at `api.py:554` (`exception_handler(403)`),
   not 535. Line counts now: `api.py` 2050, `console.py` 238 (smaller after
   `share-recipient-read`), `grants.py` 382, `auth.py` 175 (plus
   `authorize_document_read` from `share-recipient-read`), `models.py` 428,
   `db.py` 135. Find code by name, not by the line numbers below.
5. **`share-recipient-read` is built first** and is on main before this
   change is built; the result page's links are opened as the recipient in a
   test. The recipient's pages read `request.state.shared_only` set by the
   `document-read` gate; this change does not touch that gate.
6. **#437 is closed**, so the share form and revoke button are walked in a
   real browser. **#442**: its routes are gated on main; its production
   rollout (6.1, 6.3) is still the gate before a non-reader gets a login.
   This change may be built, merged and deployed before that: an issuer can
   share, and nobody who is not a reader can log in to receive it yet.


Code references are to origin/main `8bbbcec`.

## Decisions

- **No widening.** A share adds no way to a grant that `POST /grants` does not
  have; it may only narrow what `POST /grants` allows (always a document
  scope, always an expiry, never the beheerder role, never a role that is
  switched off). Every share route calls the guard `POST /grants` calls:
  `_guard_grant_admin` (`api.py:449`), which is `auth.authorize_grant_issue`
  and nothing else. The console already receives it as `admin_guard`
  (`console.py`, `_mag_beheren`, used by the roles page). The form, the issue,
  the list, the result page and the revoke all sit behind it. Refusing is the
  same 403. There is no beheerder path (issue #417).
- **A share is a batch of grants.** `shares.share` calls `grants.issue_grant`
  once per document, so every grant gets its own `grant_issued` event in the
  key-lifecycle stream, exactly as if it had been issued over the API. The
  grants themselves are ordinary grants: `authorize`, the reveal routes and
  `share-recipient-read` treat them like any other.
- **Least by default.** The level defaults to PPL 0 (placeholders only) and the
  expiry to 30 days; raising either is a choice the sharer makes. A share
  always has an expiry: the form does not offer "never".
- **All or nothing.** One share is one transaction: the grants, their audit
  events and the `share_id` commit together or not at all. Everything that can
  refuse (the gate, validation, the index read for a topic) happens before the
  first row is written.

## Storage

`share_id` is a nullable `VARCHAR` column on `grants`: `GrantRecord.share_id`
in `models.py` and `("grants", "share_id", "VARCHAR")` in `db._COLUMNS`, the
established list for columns added to an existing table. NULL for every grant
issued over the API or the CLI, before and after this change.

No `shares` table. Document deletion deletes the grant rows of the document
(`deletion.py:174-180`); with the id on the grant row it needs no change, and
a share simply holds one grant fewer. A share whose last grant row is gone no
longer exists, and the audit events of its grants remain.

The column has no index. The two reads by share id (the page of one share,
the revoke) and the grouping for the list scan `grants`, which holds thousands
of rows at most. `db._COLUMNS` adds columns only; an index would need its own
migration step, and nothing here is slow enough to ask for one.

Two consequences, accepted:

- The scope a share was made from (which dossier, which topic) is not stored.
  A share is the documents it was issued for at that moment. The list of
  shares shows the recipient, the sharer, the dates, the level and the number
  of documents, not "dossier X".
- The key-lifecycle events do not carry the share id (`grant_issued` has no
  such field, and "same audit as `POST /grants`" means the same events). The
  trail shows N grants with one actor, one recipient and one moment.

`grants.py` is 359 lines and is not changed. `issue_grant` and the
`GrantStore` protocol keep their signatures; `shares.share` sets `share_id` on
the rows it just issued, in the same session, and raises when a row is not
there (a store that is not the Postgres one), rather than issue a share that
cannot be revoked as one.

## `shares.py`

```
share(session, store, key_audit, scope, recipient, *, ppl=None, role=None,
      expires_at, actor, index=None) -> Share
revoke(session, store, key_audit, share_id, actor) -> int
```

The two reads, `listing` and `get`, are not in `shares.py`: see "Amended
2026-12-23".

**Scope to documents.** `scope` is a kind (`document`, `topic`, `dossier`) and
an id. The documents are the live ones, by the console's one hiding rule
(`console_data.hidden_condition` over `latest_state_subquery`):

- document: that document, if it is live;
- dossier: every live member in `dossier_documents`. Its own query, not
  `console_list.documents`: that one stops at `CAP = 200` rows for the page,
  and a share of a 405-document dossier must not silently be a share of 200;
- topic: membership lives in the search index only (`models.Topic`). The
  members are the entries of `index.documents_in(str(topic.dossier_id))` whose
  `topics` hold the topic id, as `topic_labels` reads them, intersected with
  the live members of that dossier in the database, so a stale index entry
  for a deleted document issues nothing. `documents_in` returns at most
  `limit` entries (10000 by default) and does not say when it cut off. If it
  returns exactly `limit`, the membership may be incomplete and the share is
  refused, nothing issued: a share that silently misses the documents past the
  limit is worse than none.

**Index down.** `documents_in` raises `SearchUnavailable`. It is not caught in
`shares.py`; it is raised before any grant is issued. The console answers 503
with an HTML page, the share form again with "De zoekindex is niet bereikbaar;
er is niets gedeeld." above it and what was filled in kept, not a JSON body in
a browser. Sharing a document or a dossier does not read the index and works
without it.

**Refused before any write** (each with its own message, none issuing
anything): an empty recipient; both or neither of `ppl` and `role`; `ppl`
outside 0–3; a role that does not exist (as `POST /grants` refuses it); a role
that is switched off; the role `beheerder`; an expiry that is missing, not timezone-aware or not in the
future; an unknown document, topic or dossier; a scope with no live document.

A role that is switched off is refused although `POST /grants` accepts it. Its
grants would reveal nothing (`roles.resolve` returns the empty set) and, under
`share-recipient-read`, open nothing either: the sharer would get a result
page full of links that answer 403. Refusing says so at the moment it can be
fixed.

The beheerder role is refused because `caller_holds_role` counts any active
grant naming it, document-scoped or not: a share "at role beheerder" would
make its recipient someone who may delete documents (`authorize_delete`).
`POST /grants` can still do that, deliberately; a share is not the place.

**Domain.** Each grant is issued on its document's own domain
(`pipeline.document_domain`). `POST /grants` defaults to the default domain; a
share that did the same would issue grants that reveal nothing on a document
of another domain.

**Types.** `ppl` expands through `types_for_ppl`, as `POST /grants` does; a
role is stored as the role name with an empty type list, and resolved at use.

**Revoke.** `revoke` selects the share's active grant rows
`with_for_update()`, calls `grants.revoke_grant` for each and returns how
many, all in the caller's one transaction. The lock is what makes two revokes
at the same moment safe: the second waits, then finds no active row and writes
nothing. Without it both would read the rows as active and each grant would
get two `grant_revoked` events. Already revoked grants are skipped: `revoke_grant` writes a `grant_revoked` event even when the store had
nothing to do, so revoking a share twice would otherwise write every event
twice. An unknown share id is a 404. The actor is the caller.
(`POST /grants/{id}/revoke` records the actor as the literal `"operator"`,
`api.py:1878`; that is not changed here and is reported separately.)

**Sharing twice.** A second share of the same documents with the same
recipient issues new grants under a new share id. Revoking one leaves the
other in force. No de-duplication: two shares are two decisions.

## Console

`console_share.py`, mounted from `console.py` like the other pages:

| Route | Does |
|---|---|
| `GET /console/share?document=<id>` / `?topic=<id>` / `?dossier=<name>` | the form: what is shared (name and number of live documents), recipient, level or role, expiry |
| `POST /console/share` | issues, then 303 to the result page |
| `GET /console/shares` | the shares: recipient, sharer, issued, expires, level, active and revoked grants |
| `GET /console/shares/{share_id}` | the result page, also the page of an existing share |
| `POST /console/shares/{share_id}/revoke` | revokes, then 303 back |

All five call the guard first. The share routes mount only where a grant store
is configured, as `POST /grants` does; `api.py` passes the grant-store helper
("Amended 2026-12-23") and the guard to `build_router`.

`/console/shares` shows the 200 most recently issued shares and says how many
there are in all, like the document list (`console_list.CAP`).

**The refusal page.** A browser that gets a 403 is shown `geen_toegang.html`,
which says "Je bent binnen, maar niet op de leeslijst" and tells the caller to
ask for `WORDSWORTH_CORPUS_READ_LABELS`. For a corpus reader who is not an
issuer that is false: he is on the list. The 403 handler (`api.py:535`) gets
the refusal's detail already; for the grant-admin refusal it renders a second
text: logged in as this name, may read, may not share or manage roles, and the
setting that decides it is the issuer labels. It names no label that is on the
list. `/console/roles` gets the right text with it.

"Delen" appears on the document, topic and dossier pages only for a caller who
may issue. Those pages are rendered by `console_document.py` (new in
`share-recipient-read`), `console_topics.py` and `console_dossier.py`; each
gets `may_issue` through its `mount` and passes one boolean to its template. The page asks the same function: `api.py` gains
`_may_issue(request) -> bool` next to `_guard_grant_admin`, which becomes
"raise 403 unless `_may_issue`". One decision, asked twice. A caller who types
the address anyway gets the 403. The sentence on the document page, "De console
mag er zelf geen uitgeven", goes.

**Result page.** Per document: `document <hash8>` (see "No value"), a link to `/console/documents/{id}`,
and a link to `/documents/{id}/redacted.pdf` when a `BoxMap` row exists, or
"nog geen gelakte PDF" when not (354 of the 415 documents of the pilot dossier
have one). It states the recipient exactly as stored, that the recipient must
be logged in under exactly that name and finds the documents under
`/console/gedeeld`, and that a level above PPL 0 is revealed from the document
page under the recipient's own login. Those links answer 200 for the recipient
because of `share-recipient-read`, and for no other reason.

**No value in any message.** Messages, pages and audit events of a share name
documents by id, by `document <hash8>` and by counts. None carries a PII value
from a document; the form has no free-text field besides the recipient.

That includes the filename. `console_data.label(doc)` returns the filename a
document arrived under, which is not pseudonymised and in Woo files often
holds a name. The share form, the result page, the list of shares and every
refusal use `shared_documents.neutral_label(doc)` from `share-recipient-read`
instead, for every caller, issuer and reader included: the result page is the
thing a sharer copies and passes on. Dossier and topic names are shown as
they are everywhere else in the console. Decision of the main session,
recorded in #444.

## At archive time

The console spec's Purpose says the console "has no authorisation, keys or
audit of its own; and it cannot issue a grant". After this change the second
half is false: it can, through the grant gate. A delta cannot edit a Purpose,
so the archive step edits that sentence by hand: the console issues grants
only through the gate, function and audit of `POST /grants`.

## Line counts

| File | Lines now | Change |
|---|---|---|
| `shares.py` | 138 | none |
| `share_scope.py` | 111 | none |
| `share_reads.py` | new | under 200: `listing`, `get` |
| `console_share.py` | new | under 200 |
| `grants.py` | 382 | none |
| `auth.py` | 193 | none |
| `models.py` | 431 | none |
| `db_migrations.py` | 85 | none |
| `read_gate.py` | 185 | `Gate.allows`; stays under 200 |
| `api.py` | 2051 | the grant-store helper, the arguments to `build_router`, and the second text in the 403 handler |
| `console.py` | 213 | one `mount` call and its parameters; `may_issue` handed on to the three page modules |
| `console_dossier.py` | 135 | `may_issue` in `mount`, one boolean to the template |
| `console_topics.py` | 156 | the same |
| `console_document.py` | 82 | the same |
| `templates/` | | `share.html`, `share_result.html`, `shares.html` new; a "Delen" link in `document.html`, `dossier.html`, `topics.html`; the issuer text in `geen_toegang.html` or a second template |

Files already over 200 lines are touched at call sites only. Tests go in
new files (`tests/test_console.py` is 518 lines).
