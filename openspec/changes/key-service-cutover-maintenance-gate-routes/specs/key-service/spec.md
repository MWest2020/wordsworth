## ADDED Requirements

### Requirement: Deletion, grant, role and console role writes are paused in maintenance

While maintenance mode is on, `DELETE /documents/{document_id}`,
`DELETE /dossiers/{dossier_id}`, the role and group-role writes
(`POST /roles`, `PUT /roles/{name}/types`, `POST /roles/{name}/deactivate`,
`POST /roles/{name}/activate`, `PUT /group-roles/{group}/{role}`,
`DELETE /group-roles/{group}/{role}`), the grant writes (`POST /grants`,
`POST /grants/{grant_id}/revoke`) and the four console role writes
(`POST /console/roles`, `POST /console/roles/switch`,
`POST /console/group-roles`, `POST /console/group-roles/delete`) SHALL be
paused routes: each SHALL refuse with 503, `Retry-After: 60` and a detail
naming maintenance before its body is read, and nothing SHALL be written. On
these routes the caller's right is checked in the body, so the 503 SHALL come
first. Reads SHALL stay up: searching, the console's pages and reveal SHALL
answer as when maintenance is off.

#### Scenario: A deletion or grant write refuses in maintenance

- **WHEN** maintenance is on and a caller sends a request to one of these
  routes
- **THEN** the answer is 503 with `Retry-After: 60`, before any check of the
  caller's right, and no document, audit, mapping, key, grant, role or
  group-mapping row has changed

#### Scenario: Reads stay up

- **WHEN** maintenance is on and a caller searches, opens a console page or
  reveals
- **THEN** each answers as when maintenance is off
