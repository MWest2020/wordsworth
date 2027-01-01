---
status: current
last_reviewed: 2027-01-01
---

# Pseudonymise and reveal

Pseudonymise documents with keys the organisation holds, then let one person
see one type of value in one document for a limited time. The full rules are
in [grants](grants.md); how the keys work is in
[how Wordsworth works](../explanation/how-wordsworth-works.md#4-replacement-anonymise-or-pseudonymise).

You can try every step except the upload in the [local demo](local-demo.md).
It prints a document id and an active grant for the caller `mark`.

## Before you start

- The installation runs in reversible mode: `WORDSWORTH_REVERSIBLE=true`, with
  OpenBao configured for the key-encryption key ([key management,
  ADR-0002](../explanation/adr/0002-key-management.md)).
- Two keys: one for an **issuer** (label on `WORDSWORTH_GRANT_ISSUER_LABELS`),
  in `$ISSUER`, and one for the person who will read, in `$READER`. They may be
  the same caller.

## 1. Pseudonymise

Upload as in [anonymise a document](anonymise-a-document.md). In reversible
mode each value becomes a code, `[TYPE:8 hex]`:

```
Dit besluit betreft [PERSON:fc796423], burgerservicenummer [BSN:ba6f7e7a].
```

The same value gets the same code in every document of the same
**domain**: one person can be followed through a dossier without anyone seeing
the name. Give a batch its own domain with `?domain=<name>` on `/ingest`; each
domain has its own keys.

## 2. Issue a grant

As the issuer:

```sh
curl -s -H "X-API-Key: $ISSUER" -H 'content-type: application/json' "$API/grants" -d '{
  "recipient": "<reader label>",
  "allowed_types": ["PERSON"],
  "document_id": "<document_id>",
  "expires_at": "2027-01-31T00:00:00+00:00"}'
```

Keep the `grant_id` from the response. Leave out `document_id` only if the
installation allows global grants; by default it does not. Instead of
`allowed_types` you can give a privacy protection level (`ppl`) or a `role`.

## 3. Reveal

As the reader:

```sh
curl -s -H "X-API-Key: $READER" -H 'content-type: application/json' \
  "$API/documents/<document_id>/reveal" -d '{"grant_id": "<grant_id>", "types": ["PERSON"]}'
```

The response has the text with the granted types shown and every other type
still as a code, plus what was revealed, authorised, resolved and withheld.
As a PDF:

```sh
curl -s -H "X-API-Key: $READER" -H 'content-type: application/json' -o onthuld.pdf \
  "$API/documents/<document_id>/reveal.pdf" -d '{"grant_id": "<grant_id>", "types": ["PERSON"]}'
```

Every refusal is the same `403`, whether the grant is unknown, revoked,
expired, for another person or another document: a refusal tells the caller
nothing about the document.

## 4. See who looked

The reveal wrote a `deanonymize` record to the document's audit trail: the
caller, the grant, the types and the codes, never the value.

```sh
curl -s -H "X-API-Key: $ISSUER" "$API/documents/<document_id>" \
  | python3 -c "import json,sys; [print(s['ts'], s['step'], s.get('payload',{}).get('caller')) for s in json.load(sys.stdin)['steps'] if s['step']=='deanonymize']"
```

## 5. Withdraw

```sh
curl -s -X POST -H "X-API-Key: $ISSUER" "$API/grants/<grant_id>/revoke"
```

From then on the grant opens nothing. Rights for groups of people go through
roles and identity-provider groups instead of single grants; see
[roles](roles.md). Sharing a set of documents from the console issues a batch of
grants; see [grants: shares](grants.md#shares-a-batch-of-grants-console-share-service).

## Pseudonymise a CSV

A spreadsheet export goes through `POST /datasets/pseudonymize` with a profile
that names the columns; the same value gets the same code as in the documents.
See [dataset pseudonymisation](dataset-pseudonymisation.md).

## The keys

The keys stay in the installation: data keys per type and domain, stored
wrapped by a key-encryption key in OpenBao. Taking them to another
installation, or keeping a recovery copy elsewhere, is not built yet; see
[export keys](export-keys.md).
