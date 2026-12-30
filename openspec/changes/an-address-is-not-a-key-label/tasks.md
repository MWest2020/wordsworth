# Tasks: an-address-is-not-a-key-label

## 1. Build
- [x] 1.1 `caller_kinds.is_address`, the one test of the shape.
- [x] 1.2 `access_identity` refuses an assertion whose `email` is no address;
      the refusal does not repeat the value.
- [x] 1.3 `create_app` refuses an address-like key label beside a provider.
- [x] 1.4 `wordsworth-access-preflight` tells the kinds apart with the same test.

## 2. Tests
- [x] 2.1 `tests/test_caller_kinds.py`, with real signatures through the
      application: a token whose email is `lezer` or `uitgever` is 401 on the
      read list and the issuer list, OIDC and Access; the same token with a
      listed address is let in. Fails without 1.2.
- [x] 2.2 Beside a provider an address-like label stops the start, and the
      message holds the label and not the key. Fails without 1.3. Without a
      provider it works as before.
- [x] 2.3 The key service answers its one 401 to such an assertion
      (`tests/keyservice/test_api_reveal.py`).

## 3. Verify
- [x] 3.1 No key label in production looks like an address: 0 of 3.
- [ ] 3.2 In production after the digest bump: the pod starts, the `cli` key
      reads, and Mark's own login still opens the console.
