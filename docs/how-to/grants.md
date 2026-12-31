---
status: draft
last_reviewed: 2026-12-30
---

# Runbook: reveal grants

Grants gate the key-gated reveal endpoint per PII type. They are **shareable**
(hand the `grant_id` to whoever may reveal) and **revocable** (revoke and the
reveal stops working immediately). Every issue/revoke is recorded in the
key-lifecycle audit stream.

> **Auth.** With API-key authentication on (`WORDSWORTH_API_KEYS`, see
> [api-auth](api-auth.md)) every grant route needs a valid key, only the labels
> in `WORDSWORTH_GRANT_ISSUER_LABELS` may issue or revoke (see
> [who may issue a grant](#who-may-issue-a-grant)), and a reveal is honoured
> only for the caller the grant names as recipient. Without auth, the
> tailnet-internal mode, none of that applies: anyone who reaches the API can
> issue and revoke, and a `grant_id` is a bearer capability (anyone holding it
> can reveal what it allows). In that mode, treat `grant_id`s as secrets.

## Issue

CLI:
```sh
wordsworth grant issue --recipient auditor \
  --types PERSON,LOCATION \
  [--document <document-uuid>] \
  [--expires 2026-12-31T00:00:00+00:00]     # ISO-8601, MUST be timezone-aware
```
HTTP: `POST /grants` `{recipient, allowed_types, document_id?, expires_at?}` → 201
with the grant metadata (including `grant_id`). `--document` scopes the grant to a
single document and is **required by default** — see the next section. A
naive/invalid `expires_at` → 400.
In maintenance mode `POST /grants` answers 503 with `Retry-After: 60` instead
([maintenance mode](../reference/architecture.md#maintenance-mode)).

## Who may issue a grant

A grant is the key to clear PII: whoever can mint one can reveal everything it
allows. That is a smaller circle than "everyone with an API key", so it has its
own setting:

| `WORDSWORTH_GRANT_ISSUER_LABELS` | with `WORDSWORTH_API_KEYS` set | without API-key auth |
|---|---|---|
| `console,cli` | those labels may issue and revoke; any other caller gets 403 | unchanged |
| unset / empty | **nobody** may issue or revoke | unchanged |

Empty means *nobody* here — unlike the corpus-read scope, where empty means "off".
Forgetting to name the circle would otherwise leave exactly the hole this setting
closes: a caller who is denied `/documents/{id}/anonymized` could still mint a
grant and reveal through it.

Without API-key auth there is no caller to decide on, so behaviour is unchanged —
the documented tailnet-internal mode.

```sh
WORDSWORTH_GRANT_ISSUER_LABELS=console,cli
```

## Global (unscoped) grants are off by default

A grant without a document scope authorizes reveal on **every** document. That is
a legitimate bulk-reveal capability, but too broad to hand out by forgetting a
flag, so it is gated:

| `WORDSWORTH_ALLOW_GLOBAL_GRANTS` | Issue without `--document` | An existing unscoped grant |
|---|---|---|
| unset / `false` (default) | 400 `document_id required (global grants are not allowed)` | authorizes nothing (reveal → 403) |
| `true` | 201 | authorizes any document |

The gate is enforced in `grants.authorize()`, not only at issue, so a grant
created before the gate — or written straight into the database — is covered too.
Turning it on is a deployment decision, visible in the deployment's configmap:

```sh
WORDSWORTH_ALLOW_GLOBAL_GRANTS=true   # bulk reveal across documents
```

Prefer a scoped grant per document; reach for the flag only for an actual
cross-document task, and turn it off again afterwards.

## Issue by Privacy Protection Level (PPL)

Instead of listing types, issue at a level; the server expands it through the
PII category registry (`pii_categories.py`) and stores plain `allowed_types`.

| PPL | Reveals | AVG basis | Typical holder (per the NORA target architecture) |
|---|---|---|---|
| 0 | nothing — placeholders only | — | data teams, external parties |
| 1 | ordinary personal data (PERSON, LOCATION, BSN, IBAN, EMAIL, …) | Art. 6 | functional administrators |
| 2 | PPL 1 + special categories (GEZONDHEID, RELIGIE, ETNICITEIT, BIOMETRIE, …) | Art. 6 + 9 | privacy officers |
| 3 | everything incl. criminal data (STRAFRECHTELIJK) | Art. 6 + 9 + 10 | FG, emergency procedures |

```sh
wordsworth grant issue --recipient privacy-officer --ppl 2 [--document <uuid>]
```
HTTP: `POST /grants` `{recipient, ppl}` — `ppl` and `allowed_types` are mutually
exclusive (422 on both or neither). The response reports `ppl` whenever the
stored type set equals a level exactly. Reveal responses add `by_legal_basis`
(the revealed/withheld types grouped under Art. 6/9/10) and the reveal audit
record carries the categories touched (`c1`/`c2`/`c3`), never values. A type the
registry does not know is treated as Art. 6 (`c1`) and is *not* granted
implicitly by any level.

## Inspect
```sh
wordsworth grant show <grant_id>          # GET /grants/{id}
```

## Revoke
```sh
wordsworth grant revoke <grant_id>        # POST /grants/{id}/revoke  (idempotent)
```
In maintenance mode `POST /grants/{grant_id}/revoke` answers 503 with
`Retry-After: 60` instead
([maintenance mode](../reference/architecture.md#maintenance-mode)).

After revocation, `POST /documents/{id}/reveal` with that grant returns 403.
The `grant_revoked` record names who revoked it: the authenticated caller's
label, or `onbekend` when auth is off, the same as `grant_issued` names who
issued. Before #443 it always said `operator`, so a revoke recorded before
that fix does not say who did it.

## A document grant also opens that document for reading

A grant scoped to a document (not a global one) does two things now, not
one: it still decides what its recipient may reveal, and it also lets that
recipient read the document itself -- the anonymised PDF
(`GET /documents/{id}/redacted.pdf`) and its console page
(`/console/documents/{id}`) -- for as long as the grant is active and
unexpired, whatever its `allowed_types`. A grant at PPL 0 reveals nothing and
still counts as a share: issuing one is enough to give its recipient
something to open.

What it does not open: search, the document list, dossier pages, topics,
feedback, the export ZIP and `GET /documents/{id}/anonymized` stay behind the
corpus-read list, and a global (unscoped) grant opens nothing by this rule at
all. The recipient's own page is narrower than a reader's: no filename (the
page shows `document <hash8>` instead -- a filename is not pseudonymised),
no other recipients' grants, no reveal history, no declared combinations.
`/console/gedeeld` ("gedeeld met mij") lists every document shared with the
caller, and only those.

## Use a grant to reveal
```sh
curl -XPOST $API/documents/<doc>/reveal -H 'content-type: application/json' \
  -d '{"grant_id":"<grant_id>","types":["PERSON"]}'
```
Only the granted types are revealed; every other type stays pseudonymised. The
access is audited (actor = grant recipient, plus the `grant_id`), never logging
clear values.

**As a PDF**, with the layout intact:
```sh
curl -XPOST $API/documents/<doc>/reveal.pdf -H 'content-type: application/json' \
  -d '{"grant_id":"<grant_id>","types":["PERSON"]}' -o reveal.pdf
```
Same grant, same gates (see [pdf-redaction](pdf-redaction.md) for the full
contract) — the granted types are drawn in clear on the page, every other type
keeps its box and label. Never cached, never stored; audited exactly like
`/reveal`, as a `deanonymize` record with `view: "pdf"` and no clear value.

### Three type lists, and why they differ

| veld | betekenis |
| --- | --- |
| `authorized_types` | wat de grant toestond voor dit verzoek |
| `resolved_types` | wat er werkelijk uit de mappingstore kwam |
| `withheld_types` | gevraagde types die de grant niet toestond |

`resolved_types` is kleiner dan `authorized_types` wanneer een toegestaan type
niet in dit document voorkomt, of wanneer een token gemunt is onder een sleutel
die deze installatie niet meer heeft. Het veld wordt overgenomen uit de
auditregel die de onthulling schreef (`types`), zodat antwoord en spoor niet
uiteen kunnen lopen; `requested_types` daar is `authorized_types` hier.

`revealed_types` is `authorized_types` onder zijn oude naam. Het blijft staan
omdat clients het lezen — wie nieuw leest neemt een van de twee precieze namen.

### The caller must be the recipient

With caller authentication enabled (`WORDSWORTH_API_KEYS` set), the endpoint
refuses a caller who is not the grant's recipient — same 403, no text revealed.

This matters more than it looks. Until 2026-09-17 the recipient was recorded but
never checked, which made a `grant_id` a bearer token: one leak from a log line,
a ticket or a screenshot handed clear PII to whoever found it.

The comparison is **exact**. `Console` is not `console`, `console-2` is not
`console`. A recipient is a label from the same vocabulary as the caller, and a
reveal is the wrong place to be generous. Only surrounding whitespace is ignored.

Without caller authentication there is no caller to decide on and nothing
changes — the documented tailnet-internal mode.

> **Deploy-stap.** Turning auth on (or upgrading with it already on) means an
> existing grant whose recipient is not the caller's label now gets 403. Check
> the active grants before this goes live:
> `curl $API/grants/<id>` and compare `recipient` with the label behind the key
> that uses it.

## A refusal says nothing

Both reveal routes decide the grant before they read anything about the
document (`reveal_gate.decide`). A caller the grant does not cover gets one
answer, whatever the reason:

| caller the grant does not cover | answer |
|---|---|
| unknown grant, revoked, expired, wrong document or domain, wrong recipient | 403 `{"detail": "grant not applicable"}` |
| unknown document | same 403 — a grant covers no document that does not exist |
| superseded document | same 403 — the survivor's id is not named |
| deleted document | same 403 — not 410 |

| caller the grant covers | answer |
|---|---|
| superseded document | 409 naming the surviving document |
| deleted document | 410 |
| not yet de-identified | 409 |

Why: #487, found by the security review of #485. Before this, `reveal` and
`reveal.pdf` answered 404 for an unknown grant and for an unknown document,
409 naming the survivor of a superseded one, and `reveal.pdf` 410 for a
deleted one — for *any* grant id, including one that does not exist. Since
#485 a caller who is no reader is refused on every corpus-read route before
any lookup; the two reveal routes were the last way such a caller could learn
whether a document exists, is deleted, or which copy survives it. That
matters now that a grant id is something handed to a non-reader at all
(`share-recipient-read`, `console-share`): a shared `grant_id` is close to a
bearer token, and it should not double as a way to probe the corpus.

An operator diagnosing *why* a reveal was refused does not read the reveal
response or its logs — both say the same thing on purpose. Use a route with
its own gate instead: `GET /grants/{id}` (reader or issuer) for the grant's
status, recipient, scope and domain; `GET /documents/{id}/state` (reader) for
whether the document exists, is superseded, or is deleted.

> **Deploy-stap.** A client that branches on 404 `unknown grant` or 404
> `unknown document` from a reveal route now gets 403 `grant not applicable`
> instead. And: the former recipient of a grant scoped to a deleted document
> now gets 403, not 410 — the deletion removes exactly that grant
> (`PostgresGrantStore`), so there is nothing left that covers him.

## A token only resolves for its own document

Since 2026-09-17 a reveal resolves only pseudonyms registered for the document
being revealed. Anything else is left in place, silently.

The mapping store is global on purpose — one value, one token, across documents,
which is what makes pseudonymised text searchable. The cost was that a reveal
resolved any token it met, whoever minted it. `neutralise_foreign_tokens` closes
the entrance an attacker can walk; this closes the exit, and an exit is cheaper
to guard: there is one reveal path and an unbounded number of ways text enters a
system.

Refusals are silent by design. Reporting which tokens were refused would answer
"does this value exist elsewhere in the corpus", and that answer is itself an
oracle.

> **Deploy-stap, vóór dit live gaat.** A document with no registry rows reveals
> nothing. Documents anonymised before this change have none, so run the backfill
> as part of the rollout:
>
> ```sh
> wordsworth-backfill-pseudonyms --dry-run   # telt eerst
> wordsworth-backfill-pseudonyms
> ```
>
> In maintenance mode the second form exits 75 and prints the maintenance
> message on stderr instead of writing; `--dry-run` still runs
> ([maintenance mode](../reference/architecture.md#maintenance-mode)).
>
> Backfilled rows are marked `backfilled`, not `minted`: reading stored text
> cannot tell whether a token was minted there or arrived before the guard
> existed. That difference should be visible to whoever investigates an incident,
> not assumed away.

## Shares: a batch of grants (console-share-service)

A grant row carries an optional `share_id`: `NULL` for every grant issued
over `POST /grants` or `wordsworth grant issue`, set only when the grant was
issued as part of a share. A share is a batch of document grants issued and
revoked as a whole -- `shares.share` issues one ordinary grant per live
document of a document, a topic or a dossier, all under one `share_id` and
in one transaction (the grants, their events and the `share_id` commit
together or not at all); `shares.revoke` revokes every active grant of a
share, one `grant_revoked` event each, idempotently.

## Sharing from the console (`console-share`)

"Delen" appears on a document, a topic and a dossier page, for the same
circle as above and nobody else: a caller is offered the link, and may reach
the route at all, only when `WORDSWORTH_GRANT_ISSUER_LABELS` names him. The
`beheerder` role does not give the right to share, same as it does not give
the right to issue a grant over the API. The check is declared on every one of
these routes, so it runs before the form is read or validated: a caller
without the right gets 403 for an empty POST as for a full one, never a 422
that would tell him which fields the form wants (#645).

| Route | Does |
|---|---|
| `GET /console/share?document=<id>` / `?topic=<id>` / `?dossier=<name>` | the form: what is shared, and how many live documents |
| `POST /console/share` | issues; 303 to the result page |
| `GET /console/shares` | the 200 most recently issued shares, and the total |
| `GET /console/shares/{share_id}` | the result page, also the page of an existing share |
| `POST /console/shares/{share_id}/revoke` | revokes every active grant of the share |

The form defaults the level to **PPL 0** and the expiry to **30 days**; there
is no "never" option. A share is a snapshot of the documents live at that
moment -- a document that joins the dossier or topic afterwards is not
shared, and the scope itself (which dossier, which topic) is not stored,
only the grants it produced. Sharing a topic reads the search index to find
its members; without one configured that is a refusal (the form again, with
its message); an unreachable index is a 503 page instead, and nothing is
issued either way.

No page of this flow -- the form, the result page, the list, or a refusal --
names a document by its filename: every one uses `document <hash8>`
(`shared_documents.neutral_label`), the same as a share-only reader sees. A
caller who may read the corpus but holds no issuer label gets a 403 page
that says so, not the corpus-read-list page -- those are two different
rights, and the text must not suggest otherwise.

`shares.share` refuses before writing anything, each with its own message
that never names a document by raw UUID or filename (`document <hash8>`,
from `shared_documents.neutral_label`, same as everywhere else a share-only
reader sees a document):

- an empty recipient, or both/neither of `ppl` and `role`;
- `ppl` outside 0-3, an unknown role, or a role that is switched off -- its
  grants would open nothing, under [share-recipient-read](#a-document-grant-also-opens-that-document-for-reading);
- role `beheerder` -- a share never hands out that role;
- a missing, naive, or past `expires_at`;
- an unknown document, topic or dossier, or a scope with no live document;
- for a topic scope, the search index being unreachable (`SearchUnavailable`
  propagates, nothing issued), or its read possibly cut off at its limit.

## Notes
- Grant routes mount only when the deployment runs in reversible mode (a grant
  store is configured). In the irreversible default they are absent.
- An unscoped ("global") grant needs `WORDSWORTH_ALLOW_GLOBAL_GRANTS=true`; see
  above. Default is denied, at issue and at authorize.
- Every issue and revoke lands in the `key_lifecycle_events` table, in the same
  transaction as the grant change: append-only by trigger, hash-chained
  (`key_audit_pg.verify_chain`). Until 2026-09-23 it was a JSONL file on an
  emptyDir and did not survive a restart; `WORDSWORTH_KEY_LIFECYCLE_AUDIT_PATH`
  no longer exists.
- `WORDSWORTH_GRANT_ISSUER_LABELS` also names who may delete a document (see
  [deleting documents](deleting-documents.md)) — the same "issuer label" named
  there, since minting a grant and deleting a document are both the kind of
  act this circle exists for. A grant naming role `beheerder` is also how a
  caller is recognised as holding that role, for deletion's other door.
