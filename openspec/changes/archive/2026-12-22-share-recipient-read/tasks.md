# Tasks

Tests use three callers with their own API keys: `lezer` (on the corpus-read
list), `ontvanger` (the recipient) and `derde` (logged in, on no list, no
grant). Every refusal below is asserted as `ontvanger` or `derde`, never as
`lezer`: the side that does not hold the key.

## 1. The decision
- [x] `auth.authorize_document_read(caller, allowed_labels, *, shared)`.
      Proved by: a unit test of the truth table (on the list; off the list and
      shared; off the list and not shared; no caller and `shared=True`; empty
      list).
- [x] `shared_documents.is_shared(session, caller, document_id, now)` over the
      one query. Proved by: one database test per row of: active document
      grant (true), revoked, expired at the boundary (`now == expires_at` is
      false, one second earlier is true), no document scope, another
      document, another recipient, a recipient differing in case, a recipient
      that is a prefix, a superseded copy, a deleted document, a role switched
      off, an unknown role, a role switched back on (true).
- [x] The recipient is decided by `grants._is_recipient` in Python, after the
      SQL filters; no recipient comparison in SQL. Proved by: the rows above
      for case and prefix (false), a row for a stored recipient with
      surrounding whitespace (true), and the diff.
- [x] Several grants on one document. Proved by: a test that a revoked grant
      plus a newer active one is true, and that two active grants are true and
      one row in `listing`.
- [x] `now` is an argument everywhere; no `func.now()`. Proved by: the expiry
      boundary test passing two times one second apart without sleeping, and
      `grep -n "func.now" src/wordsworth/shared_documents.py` empty.

## 2. The two callers
- [x] `GET /documents/{id}/redacted.pdf` declares the `document-read` gate
      (`read_gate_document.DocumentReadGate`, design.md "Amended
      2026-12-22") in place of `gates.corpus_read`, so it runs before the
      document is looked up. Also proved by: `read_gate.gate_of(route) ==
      "document-read"`, and the route inventory updated (rows for the two
      routes and `/console/gedeeld`; `document-read` in `REFUSING` and in
      `undeclared_gates`) with `tests/test_read_gate.py` and the inventory
      tests green. Proved by: API tests as
      `ontvanger`: 403 before the grant, 200 and `%PDF` after, 403 on a
      neighbour in the same dossier, 403 after revoke, 200 after a new grant
      is issued following that revoke, 403 after expiry, 403
      with only a global grant where `allow_global_grants=True`, 403 for an
      unknown id; and as `derde`: 403 on the shared document.
- [x] The console document page calls the same guard. Proved by: the same list
      of cases against `/console/documents/{id}`, as `ontvanger` and `derde`.
- [x] A refusal does not tell the cases apart. Proved by: a test that the 403
      body is identical for unknown, unshared, revoked, expired and superseded.
- [x] Nothing else opened. Proved by: one parametrised test as `ontvanger`,
      holding an active grant, that each of `/console`, `/console/documents`,
      `/console/dossier?dossier=…`, `/console/search`, `/console/topics`,
      `/console/feedback`, `/console/roles`, `GET /documents/{id}/anonymized`,
      `/export/anonymized.zip` and `POST /dossiers/{id}/summaries` answers 403.
- [x] The tests that count or list policies change with the route's policy;
      the suite is NOT "unchanged". Proved by these tests, green after the
      edit:
      - `tests/test_read_gate_reader.py:67`: `READ_ROWS` also takes
        `document-read` rows, and `:71` `test_there_are_29_reader_rows` is
        restated (the redacted PDF stays a reader row; the count is checked
        against the rows, not a remembered number).
      - `tests/test_route_refusal.py:16`: its own `REFUSED` tuple is a second
        copy of `REFUSING` (`tests/route_inventory.py:155`). Single-source it:
        import `REFUSING` from `route_inventory` and delete the copy, so
        `document-read` is added once. Proved by: `grep -n "corpus-read\",
        \"grant-read" tests/` finds one tuple.
- [x] The `api-key-auth` delta is what the inventory enforces. Proved by: the
      inventory tests failing when `GET /documents/{id}/redacted.pdf` is
      recorded as `corpus-read` or declares `gates.corpus_read` (the scenario
      "A route recorded as document read that loses its gate fails the
      suite"), and `/console/gedeeld` recorded as `any-key` with no gate and
      requested as `derde` answering 200 with an empty list.
- [x] `/console/gedeeld` sets no `shared_only`, has no gate, and narrows its
      navigation itself (design.md "Amended", item 9). Proved by: a test as
      `ontvanger` (200, navigation "gedeeld met mij" and "afmelden" only), as
      `lezer` (200, full navigation), and as `derde` (200, empty list); and a
      test that the route declares no gate (`read_gate.gate_of(route)` is
      none).
- [x] A reader on the list is unaffected. Proved by: the rest of the existing
      suite green, plus a test that `lezer` gets 404 from
      `GET /documents/{id}/redacted.pdf` for an unknown id (the console
      document page has no 404: it renders "Geen gepseudonimiseerde tekst opgeslagen" for a
      reader, as today) and the full page for a document also shared with him.
- [x] `POST /documents/{id}/reveal.pdf` is untouched. Proved by: the diff, and
      `tests/test_reveal_pdf_api.py` unchanged and green.

## 3. The pages
- [x] `/console/gedeeld` for every logged-in caller. Proved by: a test with
      one caller holding a live grant, a revoked one, an expired one, one on a
      deleted document, one on a superseded copy and a global one: exactly one
      row; and a test that `derde` gets an empty list that says so and names
      the caller.
- [x] The recipient's document page: own grants only, no reveal history, no
      declared combinations, no feedback form. Proved by: a test with two
      recipients on one document asserting the other's label is absent from
      the HTML, and a test that the page of `lezer` still has all of it.
- [x] The recipient's own grants come from `shared_documents`, not from the
      50-row `grants_for`. Proved by: a test with 60 grants to other
      recipients issued after his: his page shows his grant and its reveal
      button.
- [x] No filename for a recipient. Proved by: a test with a document whose
      filename holds a seeded name: the string is absent from the recipient's
      document page (title included) and from his "Gedeeld met mij", both show
      `document <hash8>`, and the page of `lezer` still shows the filename.
- [x] No dead end. Proved by: a test that collects every `href` on the
      recipient's "Gedeeld met mij" and document page and requests each as
      `ontvanger`: all below 400.
- [x] The 403 page links `/console/gedeeld`. Proved by: a test as `derde` on
      `/console` with `Accept: text/html`.
- [x] `console.py` is smaller than 238 lines and no new file exceeds 200.
      Proved by: `wc -l` in the PR.

## 4. Docs
- [x] `docs/how-to/grants.md`: a document grant also lets its recipient read
      that document; what it does not open; the outdated "no caller
      authentication yet" caveat goes (a grant has named its recipient since
      `authorize` checks the caller). `docs/how-to/local-demo.md`: the walk
      below. Front matter `status`, `last_reviewed`.
- [x] The docs that describe the redacted-PDF check change with the code.
      `docs/how-to/api-auth.md` (the read-list section, lines 51 to 71: the
      list of routes it guards and the 403 sentence; `redacted.pdf` is decided
      by `document-read`: the list, or a grant in force on that document) and
      `docs/how-to/pdf-redaction.md` (line 211, "redacted PDF through the
      corpus-read check"; lines 8 and 187 for who may call it).
      `docs/how-to/console.md` (the page "Gedeeld met mij" and the
      recipient's narrower document page). Proved by: `grep -rn "redacted.pdf"
      docs/` shows no sentence that still says the corpus-read list alone
      decides it.

## 5. Local check

#437 is closed and the routes of #442 are gated on main (#485), so the walk
is done in a real browser as well as with curl. Step 5 includes
`GET /search`, `/hybrid` and `/ask` as `gast`: 403 each.
- [ ] In the harness (`tools/demo/serve_local.py --reset`), with the printed
      keys, as a browser would (cookie from `/console/login`,
      `Accept: text/html`). Proved by: the status codes pasted in the PR.
      0. The walk is done once with curl and once in a real browser with two
         profiles (`mark`, `gast`).
      1. `gast`: `GET /documents/{D}/redacted.pdf` 403; `/console/documents/{D}` 403.
      2. `mark`: `POST /grants` `{recipient: "gast", ppl: 0, document_id: D}` 201.
      3. `gast`: both 200 (`%PDF`); `/console/gedeeld` lists D and only D,
         as `document <hash8>` and not by its filename.
      4. `gast`: a neighbour of D in the demo dossier 403, PDF and page.
      5. `gast`: `/console/search` 403; `/console` 403 with a link to
         `/console/gedeeld`.
      6. `mark`: `POST /grants/{id}/revoke`; `gast`: PDF and page 403,
         `/console/gedeeld` empty.
- [ ] `/security-review` on the diff, clean or every finding answered in the
      PR.

Neither box in this section was run in this session: this builder's sandbox
denies `psql`, `curl` and any process that would bind a port or reach the
network, by its "don't ask" permission policy -- not a project decision, so
nothing here was relaxed to get around it. `tools/demo/serve_local.py --reset`
and the curl/browser walk, and `/security-review` (user-triggered, billed),
both need a session that has them. Everything that could be proved by
`uv run pytest` and `uv run ruff` -- sections 1 to 4 -- is done and green;
this is the one step this run could not take.
