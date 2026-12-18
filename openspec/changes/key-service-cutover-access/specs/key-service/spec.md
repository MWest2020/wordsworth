## ADDED Requirements

### Requirement: Roles, group mappings and grants move to the key service together with reveal

The key service's management endpoints SHALL become the way roles, group
mappings and grants are changed only in the same cutover in which reveal
moves to the key service. Until then wordsworth's own tables SHALL remain the
only source for them.

#### Scenario: A grant made after the move is honoured

- **WHEN** a grant is issued through wordsworth's route with the service
  driver and the grantee reveals
- **THEN** the key service's reveal decides with that grant

#### Scenario: Grants stay in wordsworth while reveal is in-process

- **WHEN** reveal runs in-process
- **THEN** grants, roles and group mappings are written to and read from
  wordsworth's tables only
