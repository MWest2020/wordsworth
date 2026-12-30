## ADDED Requirements

### Requirement: A key label and an address never name the same caller

A caller from an API key is named by the key's label and a caller from a signed
assertion by its address, and both are matched against the same label lists and
grant recipients. The two kinds SHALL NOT be able to bear the same name.

An assertion SHALL name a caller only when its `email` claim has the shape of
an address: one `@` with a non-empty part on both sides, and no whitespace,
control character or comma. Any other value SHALL yield no caller and no
groups, as a wrong signature does, for every kind of issuer. A caller who also
presents a valid key SHALL still be that key's caller.

Where an identity provider is configured, the application SHALL refuse to start
when a configured key label has the shape of an address, and SHALL name the
label and never the key. Where none is configured, key labels SHALL be accepted
as before.

#### Scenario: A token that names a key label is nobody

- **WHEN** a correctly signed, verified token for this application carries the
  `email` claim `console`, and `console` is a key label on the corpus-read list
  and the issuer list
- **THEN** the request has no caller: 401 for a program, the login page for a
  browser

#### Scenario: A person on the list is unaffected

- **WHEN** the same token carries an address that is on the list
- **THEN** the caller is that address and is answered as before

#### Scenario: A key labelled as an address beside a provider

- **WHEN** the application starts with an identity provider and a key labelled
  `mark@westerweel.work`
- **THEN** it refuses to start with an error that names the label and not the
  key

#### Scenario: A key labelled as an address without a provider

- **WHEN** the application starts with that key and no identity provider
- **THEN** it starts, and the key's caller is that label
