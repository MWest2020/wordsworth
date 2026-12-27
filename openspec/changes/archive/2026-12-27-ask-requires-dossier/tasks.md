# Tasks: ask-requires-dossier

## 1. Build
- [x] 1.1 `/ask` resolves `dossier` with `_scope`, as `/search` and `/hybrid` do:
      missing is a 400, `alle` is every dossier, no store means no scope.
- [x] 1.2 `wordsworth ask` takes a required `--dossier`, like `search`.

## 2. Tests
- [x] 2.1 `/ask` without `dossier` is a 400 and the generator is not called.
- [x] 2.2 `dossier=alle` answers over every dossier; a name narrows; an unknown
      name is a 400.
- [x] 2.3 Without a database `/ask` still answers over everything.
- [x] 2.4 The read-gate world sends `/ask` with a dossier.
- [x] 2.5 The CLI sends the dossier and refuses to run without one.

## 3. Verify
- [x] 3.1 In production after the digest bump: `/ask` without `dossier` is a
      400 with the message; with the pilot dossier it answers.

      Verified 2026-12-27 (homelab#180, `sha-8f4d817`, which also carries the 2.5 ratio of #657): without `dossier`, 400
      "name a dossier, or 'alle' for every dossier" in 0.1 s; with
      `Gooise Meren Woo-publicatie 2022` and the pilot's known question 5,
      200 in 303 s with two verified citations (`0be402b5`, `aa680cf2`),
      `budget` 5 passages sent, estimated 3,418 tokens, nothing cut. The
      expected document `103aea94` was second among the five sources (read-only
      replay of the source choice, no generation) but not cited; the answer was
      the opening of an advice letter copied from a source.
