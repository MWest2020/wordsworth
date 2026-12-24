# Tasks

`console-share` tasks section 1, and nothing else. No console route, no
`Gate.allows`. Done when every test below is green.

## 1. Sharing
- [x] `grants.share_id`: nullable column in `models.py` and
      `db_migrations._COLUMNS`. Proved by: a test that runs `init_schema` on a
      database whose `grants` table lacks it, and a test that a grant issued
      through `POST /grants` has it NULL.
- [x] `shares.share(session, store, key_audit, scope, recipient, *, ppl|role,
      expires_at, actor, index)` issues one grant per live document through
      `grants.issue_grant`, under one share id, in one transaction. Proved by:
      one test per scope (document, topic with `InMemoryIndex`, dossier)
      asserting the grant rows, their `share_id`, their domain, and one
      `grant_issued` event per grant.
- [x] A dossier holding a deleted document and a superseded copy issues no
      grant for either. Proved by: a test. A dossier of more than 200 live
      documents issues one grant for each. Proved by: a test with 201.
- [x] A topic is read from the index; a stale index entry for a deleted
      document issues nothing. Proved by: a test.
- [x] Index down while sharing a topic: nothing issued. Proved by: a test with
      an index whose `documents_in` raises `SearchUnavailable`: the call
      raises it, zero grant rows, zero audit events; and a test that sharing a
      document and a dossier works with that same index.
- [x] All or nothing. Proved by: a test with `PostgresGrantStore` and
      `PostgresKeyLifecycleAudit` on one session (not the in-memory doubles,
      which have no transaction to roll back) in which `issue_grant` fails on
      the third document and, after rollback, no grant row and no audit event
      of that share exists.
- [x] A topic whose index read returns exactly `limit` entries is refused.
      Proved by: a test with an index stub and a small `limit`: zero rows,
      zero events, and the message.
- [x] Every refusal before a write: empty recipient, both and neither of
      `ppl`/`role`, `ppl` 4, unknown role, a role that is switched off, role
      `beheerder`, expiry missing, naive, in the past, unknown
      document/topic/dossier, a scope without a live document. Proved by: one
      test per case asserting zero rows and zero events.
- [x] A refusal or error message names a document by `document <hash8>` and
      never by its filename. Proved by: a test with a document whose filename
      holds a person's name, asserting the string is absent from every message
      the service raises.
- [x] Every refusal names a document through
      `shared_documents.neutral_label(doc)`, never by raw UUID, including the
      DOCUMENT-scope refusal at `shares.py:88`
      (`raise ShareError(f"unknown document: {scope.id}")`, which the reviewer
      of the failed run found leaking the UUID). Proved by: a test that
      shares a DOCUMENT scope (a known document that is not live) and asserts
      the message contains `document <hash8>` from `neutral_label` and not the
      UUID in any form; and a test that runs every refusal case above and
      asserts no message matches a UUID regex.
- [x] `shares.revoke(session, store, key_audit, share_id, actor)` revokes every
      active grant of the share, one `grant_revoked` event each, with the
      caller as actor. Proved by: a test; a test that a second revoke returns 0
      and writes no event; a test that a grant of another share and a grant
      without a share stay active; a test that an unknown share id raises the
      not-found error.
- [x] Two revokes at once write one event per grant. Proved by: the query
      carries `with_for_update()` (asserted on the compiled statement), and a
      database test with two sessions: the first revokes and holds its
      transaction, the second blocks, and after both commit the stream holds
      exactly one `grant_revoked` per grant.
- [x] Deleting a shared document needs no change. Proved by: a test that
      deletes one document of a share and then revokes the share.
- [x] No file over 200 lines is new, and `grants.py` is unchanged. Proved by:
      `wc -l` and the diff in the PR.

## 2. Docs
- [x] `docs/how-to/grants.md`: a section that grants carry an optional share id
      (NULL for API and CLI grants), that a share is a batch of document grants
      issued and revoked as a whole, and the refusals of the service (no
      beheerder, no switched-off role, expiry required, topic needs the index).
      Update `last_reviewed`. Proved by: the diff.
- [x] `docs/reference/lock-order.md`, "The second chain: key lifecycle":
      `shares.revoke` locks the share's grant rows `FOR UPDATE` before the
      key-lifecycle advisory lock (4772). Update `last_reviewed`. Proved by:
      the diff and the two-session test above.
- [x] If a page under `docs/` lists the `grants` columns, it gains `share_id`.
      Proved by: `grep -rn "grants" docs/` showing none left without it.
      (No page enumerates the `grants` table's columns; this is vacuously
      satisfied.)

## 3. Check
- [x] `uv run ruff check src/ tests/` clean; the test run lists which database
      tests skipped (the two-session and rollback tests need a real
      PostgreSQL via `WORDSWORTH_TEST_DATABASE_URL`, on a private database).
