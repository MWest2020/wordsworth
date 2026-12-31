# Tasks: refuse-before-the-body-is-read

Callers as in `api-corpus-read-gate`: `lezer` (on the read list), `uitgever`
(issuer, no reader), `derde` (logged in, on no list).

## 1. Build
- [x] 1.1 `read_gate.before_body(*gates)`: the `add_api_route` arguments that
      declare the gates and run them before the body is read.
- [x] 1.2 The 14 routes in the proposal use it; the grant-issue and corpus-read
      calls leave their bodies.
- [x] 1.3 The inventory records those routes as declaring their gate, so
      `undeclared_gates` fails when one is dropped.

## 2. Tests
- [x] 2.1 `tests/test_refused_before_read.py`: every refusing write row, as
      `derde`, with a multipart and a malformed JSON body, is 403 with zero
      reads. On main 28 of these fail (14 routes, two bodies).
- [x] 2.2 `POST /datasets/pseudonymize` refuses `lezer` unread, reads an
      issuer's upload (the instrument works), and reads a refused one when
      `GateFirst` is taken away (#529 as filed).
- [x] 2.3 The writes not covered are exactly the login form and the two reveals.
- [x] 2.4 `tests/test_read_gate_writes.py`: a body that is not JSON is 403 for
      `derde` on feedback and topics, the same for an existing and an unknown
      id, 422 for `lezer`, and nothing is written.

## 3. Verify
- [x] 3.1 A real server on localhost answers 403 to a large upload of which only
      the first bytes were sent.
- [x] 3.2 In production after the digest bump: a key on no list gets 403 for an
      incomplete `POST /datasets/pseudonymize` and `POST /console/topics`.
      31 Dec 2026 (CET), homelab#189, on both pods, key `test`, about 1 kB sent
      of an announced 200 MB: 403 at once on both routes. Just before the
      deploy the same probe on the old image got no answer within 8 s on
      `/console/topics`, and already a 403 on `/datasets/pseudonymize`, which
      had its gate first (`GateFirst`) in that image.
