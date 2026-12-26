# Tasks: ask-requires-dossier

## 1. Build
- [x] 1.1 `/ask` resolves `dossier` with `_scope`, as `/search` and `/hybrid` do:
      missing is a 400, `alle` is every dossier, no store means no scope.

## 2. Tests
- [x] 2.1 `/ask` without `dossier` is a 400 and the generator is not called.
- [x] 2.2 `dossier=alle` answers over every dossier; a name narrows; an unknown
      name is a 400.
- [x] 2.3 Without a database `/ask` still answers over everything.
- [x] 2.4 The read-gate world sends `/ask` with a dossier.

## 3. Verify
- [ ] 3.1 In production after the digest bump: `/ask` without `dossier` is a
      400 with the message; with the pilot dossier it answers.
