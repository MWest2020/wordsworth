# Design

The architect's objective 4 and build 3 of objective 6 on #565, decided as far
as they can be before #524 is settled. The remaining choice (how reveal reads
grants) is reveal's change's, and this change is built only with it.

## The contradiction, resolved by order

Of the architect's three options (write both sides until reveal switches;
keep management in wordsworth and move it with reveal; reveal reads the
service's rows), #610's default chose the second. So:

- until reveal moves, wordsworth's `grants`, `roles` and `group_roles` are the
  only facts, written only by wordsworth, read by in-process reveal;
- when reveal moves, the service's reveal (`key-service-reveal`, already
  built) decides from the service's own tables, which this change fills by the
  copy and then keeps current through the management endpoints.

Rejected: writing both sides (two tables with one meaning and no transaction
across them; the first failed write makes them disagree); moving management
before reveal (the contradiction the architect found).

## Endpoints

On the service, behind the service token, under `/v1/access/` (new module
`keyservice/api_access.py` and `keyservice/api_access_grants.py`, each at or
under 200 lines):

| Route | Does |
|---|---|
| `POST /v1/access/roles` | create a role (`name`, `allowed_types`) |
| `PUT /v1/access/roles/{name}/types` | change its types |
| `POST /v1/access/roles/{name}/active` | body `{"active": bool}` |
| `PUT /v1/access/group-roles/{group}/{role}` | map a group to a role |
| `DELETE /v1/access/group-roles/{group}/{role}` | unmap |
| `POST /v1/access/grants` | issue a grant |
| `POST /v1/access/grants/{grant_id}/revoke` | revoke |

Every request carries `actor` (the person wordsworth authorised; wordsworth
keeps its own route checks), and every change appends the same event the
in-process code writes today (`role_changed`, `group_role_mapped`,
`group_role_unmapped`, `grant_issued`, `grant_revoked`) to the service's
key-lifecycle stream. Reads for the console (`GET /v1/access/roles`,
`GET /v1/access/group-roles`) return names and types, never a value.

## wordsworth's side

`src/wordsworth/access_operations.py` (Protocol, exceptions),
`access_operations_inprocess.py`, `access_operations_service.py`, selected by
the same `WORDSWORTH_KEY_OPERATIONS` setting so the two can never disagree.
Callers: the six role and group-role routes, the two grant routes, the four
console role writes (the same 17-route inventory as maintenance mode, minus
uploads and deletions). `group_roles` resolution at login (Keycloak groups to
roles) reads through the same interface.

## The copy

`wordsworth-cutover-copy` gets the table set `access`: `roles`,
`group_roles`, `grants`, copied as they are, checked by row counts and
row-for-row equality. The service's `beheerder` row from
`wordsworth-keyservice-init` is compared, not overwritten: if it differs from
wordsworth's, the copy aborts and names it.

## What the drop may then remove

With this change and reveal's applied, wordsworth's `roles`, `group_roles`
and `grants` have no writer and no reader in service mode. The drop change
names them together with `key_vault`, `pii_mappings`, `document_keys` and
`document_pseudonyms`.
