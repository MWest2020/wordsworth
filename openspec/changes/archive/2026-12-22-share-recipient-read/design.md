# Design: share-recipient-read

## Amended 2026-12-22: the code moved since `8bbbcec`

This design was written against origin/main `8bbbcec` (13 Nov). Since then
`api-corpus-read-gate` (#485), `keycloak-groups-to-roles`, `console-pdf-views`,
`ingest-requires-corpus-read` (#528) and the maintenance gate (#584) landed.
Where this section and the text below disagree, **this section wins**; the
decisions (#416, #444, items 1 to 11) do not change, only where the code goes.

1. **The read checks are declared gates now, not body calls.**
   `_guard_corpus_read` no longer exists. `read_gate.py` builds `Gate`
   objects (a FastAPI dependency that raises 403 and names itself), and
   routes declare them: `GET /documents/{id}/redacted.pdf` is at `api.py:692`
   with `dependencies=[Depends(gates.corpus_read)]`. The new check is
   therefore **a declared gate named `document-read`**, not a
   `_guard_document_read` helper:
   - a class `DocumentReadGate(Gate)` in a new module
     `src/wordsworth/read_gate_document.py` (as `read_gate_maintenance.py`
     holds `MaintenanceGate`; `read_gate.py` is 180 lines and stays under
     200). Constructed with the corpus-read labels and the session factory.
   - `__call__(request)`: the caller from `request.state`; when
     `authorize_corpus_read` admits him it returns without touching the
     database (a reader never reaches the grants query). Otherwise it reads
     `request.path_params["document_id"]`; an id that does not parse as a
     UUID is the same 403. It opens its own session, asks
     `shared_documents.is_shared(session, caller, document_id, now)`, and
     raises `HTTPException(403, "caller not authorized for corpus read")` --
     the corpus-read gate's detail, word for word -- unless that is true. It
     sets `request.state.shared_only = True` when the admission rested on
     the share alone, `False` otherwise.
   - `authorize_document_read(caller, labels, *, shared)` in `auth.py` stays
     the pure decision the gate calls (`auth.py` is 175 lines).
   - `read_gate.Gates` gains a `document_read` field and `read_gate.build`
     builds it from the same resolved `readers` list (one source: no route
     closes over a list still `None`). With `session_factory=None` it is the
     plain corpus-read decision (no shares without a database).
   - Because the gate is declared, it runs before the route body: before
     `document_gone.check`, before the superseded check and before the box
     map lookup. For a caller off the list an unknown, deleted, hidden,
     unshared, revoked and expired document are the same 403, as the
     section "Order of checks" below requires, and the 404/409/410 answers
     exist only after admission.
2. **The console document page** (`console.py:161`, `document()`) calls
   `_mag_lezen(request)` today, which is the corpus-read gate passed in as
   `guard`. It calls the document-read gate instead (passed into
   `build_router` as one new parameter, e.g. `document_guard`), in its body
   like every console page (console routes are body-guarded,
   `declared=False` in `tests/route_rows.py`), and reads
   `request.state.shared_only` to choose the narrow page.
   `console.py` is **238** lines now, not 233; the page moves to
   `console_document.py` as planned and `console.py` must end smaller than
   238.
3. **The route inventory** (`tests/route_rows.py`, `tests/route_inventory.py`)
   holds every route with the policy it requires, and the suite fails on a
   route that does not match its row. This change updates it in the same PR:
   - `GET /documents/{document_id}/redacted.pdf`: policy `document-read`,
     declared.
   - `GET /console/documents/{document_id}`: policy `document-read`,
     `declared=False`.
   - `GET /console/gedeeld`: a new row, policy `any-key`, `declared=False`.
   - `route_inventory.py`: `document-read` joins `REFUSING` (it answers 403
     to a caller on no list who holds no share, which is what the refusal
     suite asserts) and the declared-gate check in `undeclared_gates`.
   - `registration_mismatch` stays 0: one new registration, one new row.
4. **The maintenance gate** pauses writes. Both routes here are reads and
   declare no maintenance gate; `/console/gedeeld` is a read. Nothing to add.
5. **Groups.** `request.state.groups` (keycloak-groups-to-roles) maps groups
   to roles. A share names a recipient label; it is never matched against a
   group. A grant naming a role that a group holds is still a grant to its
   recipient only. No change from the design below.
6. **#437 is closed** (console form POSTs work in a real browser), so the
   local walk in tasks.md section 5 is done with curl and in a browser.
7. **#442.** The routes it names are all gated on main (#485; route
   inventory). What remains of #442 is the production rollout (tasks 6.1 to
   6.4 of the archived `api-corpus-read-gate`), and #487 (reveal answered
   before the grant check) is closed. The rule stands unchanged: this change
   may be built, merged and deployed; **no caller who is not a corpus reader
   gets a key or a login before 6.1 and 6.3 are recorded on #442.** The
   deploy of this change is harmless before then: without a recipient who
   is not a reader, nobody is admitted by a share alone.
8. **One spec answers for the redacted PDF** (architect FAIL on #620). The
   `api-key-auth` requirement "Corpus read is required wherever the corpus is
   returned or changed" said 403 for a caller on no list on
   `GET /documents/{id}/redacted.pdf`, which this change makes untrue for a
   recipient. The delta `specs/api-key-auth/spec.md` therefore carves that one
   route out of the rule, rewrites the scenario that lists it, and adds
   `document-read` to the closed policy vocabulary of "Every route has a
   recorded access decision" and `/console/gedeeld` to its any-key routes.
9. **`/console/gedeeld` has no gate.** It is an any-key route
    (`declared=False`, policy `any-key`), so `request.state.shared_only` is
    never set there. The page asks the corpus-read helper the gate uses
    (`auth.authorize_corpus_read`) itself and, for a caller off the list,
    narrows the navigation to "gedeeld met mij" and "afmelden". It lists the
    caller's own shares through `shared_documents.listing` whoever he is.
    **Rejected: giving the route a gate** (`document-read` or `corpus-read`).
    A gate refuses a caller on no list who holds no share for a document in the
    path; this route has no document in its path and exists for exactly those
    callers, so a gate would 403 the recipients it is for, and a caller with no
    shares yet would get a refusal instead of an empty list that says so.
10. **Tests that count policies.** `tests/test_read_gate_reader.py:67` and
    `:71` count the reader rows by policy (`READ_ROWS`, "29 reader rows");
    `GET /documents/{id}/redacted.pdf` leaves `corpus-read` for
    `document-read`, so `READ_ROWS` must include `document-read` and the count
    is restated. `tests/test_route_refusal.py:16` holds a second copy of
    `REFUSED`, next to `REFUSING` in `tests/route_inventory.py:155`; both must
    gain `document-read`. Cheap to single-source: `test_route_refusal.py`
    imports `REFUSING` from `route_inventory` (it imports from there already)
    and drops its own tuple. Done in this change.
11. **Line references below** (`api.py:711`, `console.py:163`, `api.py:678`,
   873, 1000, 1382, 1512, 1650, the 2009-line count) are to `8bbbcec`. Find
   the routes by path, not by line.


Source of the decision: issue #416 (M2), on its default. Code references are
to origin/main `8bbbcec`.

## What widens

One thing. A caller who is **not** on `WORDSWORTH_CORPUS_READ_LABELS` can now
read one document's de-identified content, in two forms, when he is the
recipient of a grant that is in force on that document:

| Surface | Today | After |
|---|---|---|
| `GET /documents/{id}/redacted.pdf` | corpus-read list only (`api.py:711`) | list, or a share on this document |
| `/console/documents/{id}` | corpus-read list only (`console.py:163`) | list, or a share on this document (narrower page, see below) |
| `/console/gedeeld` | does not exist | every logged-in caller, own shares only |

What the recipient reads is what a corpus reader reads of that document: the
redacted PDF (boxes and typed labels, nothing under the box) and the
pseudonymised text with its tokens. No clear PII is added to either. Clear
values stay behind `POST /documents/{id}/reveal`, decided per type by the grant
as today; a grant at PPL 0 reveals nothing and still counts as a share.

Who can cause the widening: only a caller who may issue grants
(`auth.authorize_grant_issue`, the issuer labels). The recipient cannot widen
his own access, and neither can a corpus reader who is not an issuer.

## What does not widen

- Every other route that calls the corpus-read check keeps calling it and
  nothing else: `/documents/{id}/anonymized` (`api.py:678`),
  `/export/anonymized.zip` (873), the topic-label routes (1000),
  `POST /dossiers/{id}/summaries` (1650), and every console page mounted with
  `_mag_lezen` (dossier home, list, search, topics, feedback).
- `GET /documents/{id}/anonymized` stays closed to a recipient although the
  same text is on his document page. Nothing in the share flow links it, and
  one surface fewer is one refusal fewer to keep right. If a recipient needs
  the text over the API, that is a new decision.
- A global grant opens nothing here, also where `allow_global_grants` is on and
  also on the name of the beheerder role. Reading everything is what the
  corpus-read list is for; a second way to it would be the second door.
- The reveal routes. The brief for this change named "the two PDF routes" as
  callers of the new function. The code says otherwise: `POST
  /documents/{id}/reveal.pdf` (`api.py:1512`) has no corpus-read check, it is
  decided by `grants.authorize` alone, exactly like `/reveal` (1382). Adding
  the new check there would be a no-op for a document grant and a **narrowing**
  for the holder of a global grant who is not on the read list. This change
  does not touch it. The callers are the redacted-PDF route and the console
  document page: two, not three.

## The decision

```python
# auth.py, next to authorize_corpus_read
def authorize_document_read(caller, allowed_labels, *, shared: bool) -> bool:
    if authorize_corpus_read(caller, allowed_labels):
        return True
    return bool(caller) and shared
```

Pure, like `authorize_delete`: the function touches no database, and the
caller resolves `shared` (as `_guard_delete` resolves `is_beheerder`). With the
list empty the scope is off and everybody reads, as today. With auth off there
is no caller, `shared` cannot be true, and the answer is the one
`authorize_corpus_read` gives today.

`shared` comes from a new module, `shared_documents.py`:

- `candidates(now)` builds the one `SELECT` over `grants` joined to
  `documents`, with the filters that are cheap and have one meaning in SQL:
  `status == 'active'`, `document_id IS NOT NULL`,
  `expires_at IS NULL OR expires_at > now`, the role either absent or an
  existing role with `active`, and the document not hidden by
  `console_data.hidden_condition` over `latest_state_subquery`.
- `live_shares(session, caller, now, document_id=None)` runs it (narrowed to
  one document when given) and keeps the rows for which
  `grants._is_recipient(caller, row.recipient)` holds, in Python.
- `is_shared(session, caller, document_id, now) -> bool`: any such row.
- `listing(session, caller, now) -> list[dict]`: those rows grouped per
  document, one row per document however many grants it has.

One selection for the decision and for the list, so the page cannot list a
document the door refuses, or the other way round.

**Recipient match: one rule, one implementation.** Who the recipient is, is
decided by `grants._is_recipient` and nowhere else: exact, surrounding
whitespace ignored. It is not rewritten in SQL, so there are no two versions to
keep in agreement and no test whose job is to compare them. The price is that
the list reads every live, active, document-scoped grant and filters in
Python; that is thousands of small rows at most, on a page a person opens. If
it ever matters, a recipient pre-filter can be added in SQL as a superset
(never as the decision).

**Expiry and the clock.** `grants.authorize` denies at `now >= expires`; the
query admits at `expires_at > now`. Same boundary. `now` is always an argument:
`shared_documents` never calls `func.now()` or the wall clock itself, so the
boundary test passes a time and does not wait for one. The guard takes
`now=None` and reads the clock through one module-level function when it is
not given, as `grants._now` does. The column is `timestamptz`, so the
naive-datetime case `authorize` guards against cannot occur in SQL.

**Several grants.** Any one row that qualifies admits. A revoked grant next to
a newer active one does not refuse, and two active grants on one document are
one row on the list (with the latest expiry among them, or "geen einddatum").

**Role.** A grant naming a role that is switched off or unknown does not count.
A role's types do not matter for reading, but "zet een rol uit" is the
breakglass, and a breakglass that stops the revealing and leaves the reading
would surprise the person pulling it. This is the stricter of two defensible
readings; see "Open to Mark".

**Domain.** Not part of the decision. The domain says which key resolves a
token; reading the redacted document resolves none.

**Hidden documents.** `delete_document` deletes the grant rows of the document
(`deletion.py:174-180`), so a deleted document has no share left. A superseded
copy keeps its grants; the hidden rule excludes it. The console spec says
"opening a single document by its id is not affected" by hiding; that stays
true for a reader on the list. For a recipient it does not apply: a share is
on a live document or it is nothing.

## Order of checks, and what a refusal tells

In `redacted_pdf` the corpus-read check runs before the document is looked up,
so a caller off the list gets 403 for an unknown id and never learns which ids
exist. The new guard keeps that: it runs first inside the session, and for a
caller off the list an unknown, hidden, unshared, revoked and expired document
all give the same 403 with the same detail, "caller not authorized for corpus
read". Only after admission do 404 and 409 exist.

The guard is the declared gate `document-read`
(`read_gate_document.DocumentReadGate`, see "Amended 2026-12-22", item 1). It
raises 403 or sets `request.state.shared_only` to whether the admission rested
on the share alone. A caller on the list never reaches the grants query.

## What the server does for a recipient's request

On a cache miss `redacted_pdf` reads the original, renders and stores the
redacted PDF under `redacted/<doc>/<render_version>/<boxmap_hash>`. A
recipient's request can now trigger that. The bytes returned and stored are
the ones a reader's request would produce; nothing recipient-specific is
cached. A document without a box map, or with a stale one, answers 409 to the
recipient as to anyone.

## What the recipient's page shows

`console_data.grants_for` lists every active grant on the document "whoever
they belong to", and `reveal_history` lists who revealed what. For a reader on
the list that is the demonstration. For a recipient it would show the names
(mail addresses, under an identity provider) of everyone else the document was
shared with: more than "that document". So a page admitted by share alone
shows the text, the state, the type counts and the caller's own grants, and
leaves out other recipients' grants, the reveal history, the declared
combinations and the feedback form. The reveal button on his own grant works
as it does today, through `/reveal`.

His own grants come from `shared_documents.live_shares` for this document,
the rows that admitted him, and not from `console_data.grants_for` filtered
afterwards: that function takes the 50 newest grants on the document and the
global ones (`limit(50)`) before anything is filtered, so on a document shared
with sixty people a recipient's own grant could fall outside the 50 and his
page would show none.

**The filename.** `console_data.label(doc)` returns the filename the document
arrived under. A filename is not pseudonymised, and filenames of Woo files
often hold names. A caller admitted by a share alone therefore never gets
`label(doc)`: the page title, the heading and the "Gedeeld met mij" rows show
`document <hash8>`, the first eight characters of the content hash in the
object key (what `label` already falls back to for a document without a
filename). `shared_documents.neutral_label(doc)` is the one place that builds
it. A reader on the list keeps the filename. Decision of the main session,
recorded in #444.

`base.html` renders seven navigation links that all answer 403 for a
recipient. Pages rendered for a caller who is not on the list show
"gedeeld met mij" and "afmelden" only. `geen_toegang.html` gains one line with
a link to `/console/gedeeld`; it links, it does not say whether anything is
there.

## What is audited

Checked: reading writes no audit record today. `redacted_pdf`
(`api.py:698-763`), `document_anonymized` (666-695) and the console document
page append nothing; the document chain is written by state transitions,
reveals (`deanonymize`), deletions and feedback. A read admitted by a share
therefore writes none either, by the same rule: this change adds no record.

What the trail does hold is the admission: `issue_grant` writes one
`grant_issued` event to the key-lifecycle stream with the recipient, the
document id and the actor, and `revoke_grant` one `grant_revoked`. So the
trail answers "who could read this document, from when until when, and who
let him" and does not answer "did he". That is the same answer it gives for a
reader on the list, where the admission is a line in a configmap and not even
an event. Whether a share read should be recorded is in "Open to Mark".

## Found and not changed

Verified on the local demo as `gast` (logged in, on no list, 2026-11-13).
These routes call no corpus-read check and answered 200:

| Route | Returns |
|---|---|
| `GET /search`, `GET /hybrid` | document ids, scores, object keys |
| `GET /ask` | a generated answer over the pseudonymised passages, with document ids |
| `GET /export/ranking.csv` | rank, document id, score, object key |
| `GET /documents/{id}`, `/documents/{id}/state` | state, timings, PII counts per type, object key |
| `GET /grants/{id}` | recipient, types, document id, for anyone who has the id |
| `POST /documents/{id}/feedback` (`api.py:787`) | appends a feedback record to the document's audit chain; no corpus-read check (read from the code, not walked) |
| `GET` and `POST /console/combinations` (`console.py:192-218`) | no guard at all: the page lists the declared combinations with their reach, and the POST overwrites a declaration (`session.merge`) (read from the code, not walked) |

So "no search" is true of what this change opens, and true of the console
(`/console/search` is 403 for a recipient), and **not** true of the API as it
stands: any logged-in caller can already call `/ask`. This change does not
make that wider or narrower.

All of these are in the scope of **#442**, and #442 is a deploy gate for this
change: no caller who is not a corpus reader gets a key or a login before it
is closed (proposal.md, "Depends on"). The recipient's document page leaves
out the feedback form and the combinations, but that is presentation; the
routes behind them are closed by #442, not here.

## Layout and line counts

| File | Lines now | Change |
|---|---|---|
| `auth.py` | 167 | + `authorize_document_read` (about 20 with its docstring; stays under 200) |
| `shared_documents.py` | new | the query, `live_shares`, `is_shared`, `listing`, `neutral_label` |
| `console_shared.py` | new | `mount(...)`: `/console/gedeeld` |
| `console_document.py` | new | the document page, moved out of `console.py` |
| `console.py` | 233 | shrinks: the document page (lines 160-190) moves out; two `mount` calls and one parameter come in |
| `api.py` | 2050 | `redacted_pdf` declares `gates.document_read` instead of `gates.corpus_read`; one argument to `build_router` |
| `read_gate.py` / `read_gate_document.py` (new) | 180 / new | `Gates.document_read`, built in `build`; the gate class in its own module |
| `tests/route_rows.py`, `tests/route_inventory.py` | | two rows changed, one added; `document-read` in `REFUSING` and `undeclared_gates` |
| `templates/gedeeld.html` | new | |
| `templates/document.html`, `base.html`, `geen_toegang.html` | | conditionals and one link |

`api.py` and `console.py` are over 200 already; they change at call sites
only, and `console.py` gets smaller. `_declared` stays in `console.py` and is
passed to `console_document.mount`. Tests go in new files
(`tests/test_console.py` is 518 lines).

## Open to Mark

Working assumptions, each overrulable:

1. **A read admitted by a share writes no audit record** (as no read does).
   The alternative is one access record per request on the document chain,
   with from-state equal to to-state as feedback does; it would also be the
   first read that is recorded, so a reader on the list would be less visible
   than a recipient.
2. **A role that is switched off takes the reading away too.** The alternative:
   reading rests on the grant alone and only revoking ends it.
3. **The recipient's page hides other recipients and the reveal history.**
4. **The recipient does not see the filename** (main session default, #444).

Items 1 to 3 are in #444. The routes in "Found and not changed" are no longer
an open question: they are #442, and #442 gates the deploy.
