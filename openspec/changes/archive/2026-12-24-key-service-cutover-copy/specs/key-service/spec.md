## ADDED Requirements

### Requirement: wordsworth's key state is copied into the key service complete and verified, or not at all

A copy of wordsworth's key vault, mappings, document keys, token registry and
known documents into the key service's database SHALL be verified before it is
kept: row counts per table, key-vault rows equal, every mapping decrypting to
the same value under the copied keys, every sealed original opening, every
domain equal to its `register` record, and every token in a live document's
current text present in that document's copied registry. Any failed check
SHALL leave the service's copied tables as they were before the copy. The copy
SHALL NOT change which driver wordsworth uses.

#### Scenario: A mismatch leaves nothing behind

- **WHEN** one copied mapping does not decrypt to the same value under the
  service's keys
- **THEN** the copy exits non-zero, names the failed check, and the service's
  copied tables are empty

#### Scenario: An incomplete registry aborts the copy

- **WHEN** a live document's current text holds a token that is not in
  wordsworth's registry for that document
- **THEN** the copy exits non-zero and nothing is kept

#### Scenario: A copy needs maintenance mode and an empty target

- **WHEN** a copy is started while maintenance mode is off, or while one of
  the service's copied tables holds a row
- **THEN** it is refused before anything is read or written

#### Scenario: A rehearsal keeps nothing

- **WHEN** a rehearsal runs and every check passes
- **THEN** it reports the counts and both databases are unchanged

#### Scenario: Nothing switches

- **WHEN** a copy has completed
- **THEN** wordsworth still uses its in-process drivers and
  `WORDSWORTH_KEY_OPERATIONS=service` still refuses to start

### Requirement: The copy never shows a value and records where the window starts

The copy SHALL report counts and check names only, never a clear value, a
token or key material, in its output or its logs. A successful copy SHALL
append a `cutover_copied` event to the key service's key-lifecycle stream and
one to wordsworth's, each naming the other side's head, and the verification
window of the drop SHALL be measured from wordsworth's event.

#### Scenario: A failing run shows no value

- **WHEN** a copy fails a check
- **THEN** its output and logs hold counts and the check's name, and none of
  the values, tokens or keys it compared

#### Scenario: The window event exports and verifies

- **WHEN** a range of wordsworth's key-lifecycle events containing the
  `cutover_copied` event is exported and verified
- **THEN** the verification passes, because no payload field has the name of
  an envelope field

#### Scenario: A completed copy is recorded on both sides

- **WHEN** a copy completes
- **THEN** both key-lifecycle streams hold one `cutover_copied` event and both
  chains verify
