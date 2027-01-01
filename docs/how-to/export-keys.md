---
status: current
last_reviewed: 2027-01-01
---

# Export keys

**Not built yet.** There is no route, command or screen that exports
Wordsworth's keys today. This page says what exists, what the export will do,
and what it waits on.

## What exists today

- **Where the keys are.** Each type in each domain has its own data key; every
  original document has its own data key too. All of them are stored in
  PostgreSQL only wrapped by a key-encryption key in OpenBao Transit
  ([ADR-0002](../explanation/adr/0002-key-management.md),
  [ADR-0008](../explanation/adr/0008-envelope-encryption-of-originals.md)).
  The wrapping key never leaves OpenBao.
- **Backups.** A database backup holds the wrapped keys and the encrypted
  values; it is readable only together with the organisation's OpenBao key.
  Protecting and backing up OpenBao itself is the operator's job, outside
  Wordsworth.
- **An escrow seam.** `src/wordsworth/escrow.py` defines `deposit` and
  `recover` and an age-style driver (X25519, HKDF-SHA256,
  ChaCha20-Poly1305). The rotation routine in `src/wordsworth/key_lifecycle.py`
  deposits each new key there. Both are tested code; no route or command calls
  them, and the driver's vault lives in memory.
- **Deleting is supported**: deleting a document destroys its keys
  ([deleting documents](deleting-documents.md)).

## What the export will do

The design is the OpenSpec change
[`key-export-escrow`](../../openspec/changes/key-export-escrow/proposal.md):

- `POST /v1/export` on the key service, plus a command: every key of a
  domain, **each re-wrapped under a public key the receiving side supplies**,
  in a signed bundle with a manifest (counts, key ids, the wrapping-key
  reference). No clear key byte in the bundle.
- The bundle also carries the domain's encrypted values (still ciphertext), its
  token registry, and its documents' ids, so the receiving installation can
  actually reveal.
- Import of a bundle into another key service.
- Only a `beheerder` may export or import; every export and import is audited
  with who, which domain, how many keys and the receiving key's fingerprint,
  never key material.

Its tests are written down before the code: a bundle scanned for every key's
bytes, refusals without a receiving key, and a round trip in which every value
and original of the domain opens in a second installation.

## What it waits on

1. **The cutover to the key service.** The export is a key-service route, and
   Wordsworth does not use the key service yet. The remaining changes are
   `key-service-cutover-operations`, `key-service-cutover-access`, reveal
   moving to the service, the switch itself and dropping the old tables
   (`openspec/changes/key-service-cutover*`). The switch stays frozen until
   after 7 January 2027.
2. **Chain order.** The proposal places the export after `search-by-value`.
   The [plan](../explanation/roadmap-backbone-and-ui.md#5-key-export) proposes
   to build the export first.

The estimate is in the plan:
[roadmap: backbone and UI](../explanation/roadmap-backbone-and-ui.md).
