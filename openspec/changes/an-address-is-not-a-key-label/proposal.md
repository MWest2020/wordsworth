# an-address-is-not-a-key-label

## Why

Issue #530, from the review of #528 (Low; not exploitable without a change at
the identity provider). A caller from an API key is named by the key's label, a
caller from a signed assertion by its `email` claim, and both are matched as
plain strings against the same lists: `WORDSWORTH_CORPUS_READ_LABELS`,
`WORDSWORTH_GRANT_ISSUER_LABELS` and a grant's recipient. The lists hold key
labels such as `console` and `cli`. A verified token whose `email` claim is
`console` was that key's caller, on the read list and the issuer list both.
Today only the provider stands in the way, by not issuing such a claim.

## What changes

- An assertion names a caller only when its `email` claim has the shape of an
  address (`local@domain`). Anything else yields no caller, like a bad
  signature. This holds for OIDC and for Cloudflare Access, and for the key
  service, which reads the claim through the same function.
- The same collision from the other side: with an identity provider
  configured, the application refuses to start when a key is labelled as an
  address, and names the label. Its holder and that person would be one caller.

## Why the shape and not a prefix

The issue offers both. Naming identity callers `oidc:<address>` would change
every place a caller's name is stored or typed: the lists in the homelab, the
recipients of existing grants, the audit trail, the share form. Existing grants
to a person would stop working, or need rewriting in a table whose history is
append-only. The shape separates the kinds with no data change.

Refusing to start rather than skipping the key: a skipped key is a 401 nobody
can explain.

## What does not change

- Callers in production: both people on the lists are addresses, and none of
  the three key labels is (counted 2026-12-30, without reading the keys).
- Without an identity provider a key label may be anything, as before: nobody
  else can bear the name there.
- `email_verified`, groups, and a sent key beating an assertion.
