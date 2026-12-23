# Tasks

Built after `share-recipient-read` (#439) and `console-share-service` are on
main (#437 is closed). No non-reader gets a login before #442's rollout (6.1,
6.3) is recorded. See design.md "Amended 2026-12-22" for where the code goes
now. Section 1 (the `grants.share_id` column, `shares.share`, `shares.revoke`,
scope selection, all-or-nothing, the refusals before a write) moved to
`console-share-service`; the numbers below are kept so references hold. Every
task here proves the console on top of that service. If the run gets long,
finish it; do not split the change again (design.md "Amended 2026-12-23").

## 2. The gate
- [ ] All five routes call `gates.grant_admin` (`read_gate`), which is
      `authorize_grant_issue`. Proved by: one parametrised test over the five
      routes as a logged-in caller who is not an issuer label, including one
      who is on the corpus-read list and one who holds the beheerder role: 403
      each, zero grant rows, zero audit events.
- [ ] `Gate.allows` and the `grant-admin` gate are one decision. Proved by: a
      test that "Delen" is absent from the document, topic and dossier page
      for a corpus reader who is not an issuer, and present for an issuer; and
      the existing grant-admin tests unchanged and green.
- [ ] An empty issuer list refuses everybody. Proved by: a test.
- [ ] Maintenance pauses sharing. Proved by: a test that with maintenance on,
      `POST /console/share` and `POST /console/shares/{id}/revoke` answer 503
      and write no grant row and no event; and the route inventory updated
      (five rows, the two POSTs `paused=True`) with the inventory tests
      green.

## 3. Console
- [ ] `share_reads.py`, new and under 200 lines: `listing(session)` and
      `get(session, share_id)`, read-only; `shares.py` unchanged. Proved by:
      tests in `tests/test_share_reads.py` that `listing` gives one entry per
      share, newest first, with recipient, sharer, issued, expires, level or
      role and the numbers of active and revoked grants; that a grant without
      a share id is in neither read; that `get` gives the share's grant ids
      and `None` for an unknown id; a console test that an issuer gets 404 on
      `GET /console/shares/{unknown}` and on its revoke, with no event
      written; `wc -l` and the diff in the PR.
- [ ] `api.py` has one helper that resolves the grant store, used by the
      console mount and the API routes. Proved by: a console test that shares
      with a `grant_store_factory` configured and finds the grants through
      `GET /grants/{id}`; the existing grant and reveal tests unchanged and
      green; no other place in the diff's `api.py` choosing between
      `grant_store_factory` and `grant_store`.
- [ ] The form, the list, the result page, revoke. Proved by: console tests
      per route in `tests/test_console_share.py`.
- [ ] Defaults PPL 0 and 30 days. Proved by: a console test posting the form
      with only a recipient.
- [ ] The result page links the document page for every document and the
      redacted PDF only where a box map exists. Proved by: a test with one
      document with and one without a `BoxMap` row.
- [ ] The recipient can open what the result page lists. Proved by: a test
      that shares a dossier, collects the links from the result page and
      requests each **as the recipient** (not on the corpus-read list): 200;
      and after revoke: 403. This test fails without `share-recipient-read`.
- [ ] Index down: 503 as an HTML page (the form, the message, the input
      kept), nothing issued. Proved by: a console test with
      `Accept: text/html` asserting the status, the content type and the
      message.
- [ ] No index configured is a different path: a topic share is refused with
      the service's refusal (`ScopeError`, arriving as `ShareError`), not with
      the index-unreachable page. Proved by: its own console test, with the
      app built without a search index, asserting the refusal on an HTML page,
      not 503, zero grant rows and zero audit events.
- [ ] No value in a message. Proved by: a test that the form, the result page,
      the list and every refusal contain none of the seeded clear values of
      the shared documents. One of the seeded documents has a filename that
      holds a clear value (a person's name); that string is absent from every
      one of those pages, for the issuer too, and the pages show
      `document <hash8>`.
- [ ] `/console/shares` shows at most 200 shares and the total. Proved by: a
      test with 201 shares.
- [ ] A corpus reader who is not an issuer gets the issuer refusal, not "niet
      op de leeslijst". Proved by: a test as such a caller with
      `Accept: text/html` on `/console/share?document=…` and on
      `/console/roles`: 403, the page names the caller, says he may not share,
      and does not contain "leeslijst" or `WORDSWORTH_CORPUS_READ_LABELS`; and
      a test that a caller off the read list still gets the read-list page on
      `/console`.
- [ ] No file over 200 lines is new, and `grants.py` and `shares.py` are
      unchanged. Proved by: `wc -l` and the diff in the PR.

- [ ] The console spec's Purpose is edited when this change is archived ("it
      cannot issue a grant" becomes "it issues grants only through the gate,
      function and audit of `POST /grants`"). Proved by: the archive PR's diff.

## 4. Docs
- [ ] `docs/how-to/console.md`: "it cannot issue grants" is no longer true;
      say that an issuer can share from the console and point to
      `grants.md`. In `docs/how-to/grants.md`, "There is no console route or
      page for this yet" goes. Proved by: both files in the PR diff, and a
      search for those two sentences under `docs/` finding nothing.
- [ ] `docs/how-to/grants.md`: sharing from the console, who may (issuer
      labels), defaults, that a share is a snapshot, revoking, the index for a
      topic. Front matter `status`, `last_reviewed`. Proved by: the file in the
      PR diff with both front matter keys set.
- [ ] `docs/reference/architecture.md` (the paragraph at "four console role
      writes" that lists the writes paused under maintenance): add
      `POST /console/share` and `POST /console/shares/{share_id}/revoke`.
      Proved by: the file in the PR diff, and the route inventory test green.

## 5. Local check

In a real browser with two profiles (`mark`, `gast`), not with curl alone:
the share form and the revoke button are form POSTs (#437 is closed).
- [ ] In the harness (`tools/demo/serve_local.py --reset`), in a browser
      session as `mark`: share the demo dossier with `gast` at PPL 1 (28
      grants: the two deleted letters and the superseded scan get none). As
      `gast`: open one link from the result page (200), open
      `/console/gedeeld` (28 rows), `/console/share?dossier=…` (403). As
      `mark`: revoke. As `gast`: the same link (403). Proved by: the status
      codes and the two counts pasted in the PR.
- [ ] `/security-review` on the diff, clean or every finding answered in the
      PR.
