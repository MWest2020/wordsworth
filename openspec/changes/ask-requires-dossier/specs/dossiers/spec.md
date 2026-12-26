## MODIFIED Requirements

### Requirement: A search states its scope

Searching SHALL take a dossier scope: `/search`, `/hybrid`, and `/ask`, which
searches before it answers (change `ask-requires-dossier`). Searching across
all dossiers SHALL remain possible as an EXPLICIT choice and SHALL NOT be what
happens when the scope is left out.

A forgotten scope that silently means "everything" is the mistake this exists to
make impossible. In a system that holds personal data, the widest possible answer
must never be the one you get by not thinking.

Results SHALL come only from the dossiers in scope.

Where there is no store of dossiers to resolve a name against, there is nothing
to scope to, and a scope SHALL NOT be required — requiring one that cannot be
satisfied would leave search unusable. Such a deployment searches everything, as
it did before. This is a condition of the requirement and not a way around it:
the moment dossiers exist, naming one is compulsory.

#### Scenario: A scoped search answers from that dossier only

- **WHEN** a search names one dossier
- **THEN** no hit comes from a document that is not a member of it

#### Scenario: A search without a scope is refused

- **WHEN** a search names no scope at all, and dossiers can be resolved
- **THEN** it is refused, and does not fall back to searching everything

#### Scenario: A deployment without dossiers keeps searching

- **WHEN** a search is performed where no dossiers can be resolved at all
- **THEN** it answers over everything, as it did before

#### Scenario: Searching everything is possible and deliberate

- **WHEN** a search explicitly asks for all dossiers
- **THEN** it answers from all of them
