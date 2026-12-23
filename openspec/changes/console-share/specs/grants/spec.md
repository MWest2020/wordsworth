## ADDED Requirements

### Requirement: The console shares through the issuer gate with the least defaults

The console SHALL offer "Delen" on a document, a topic and a dossier page, and
SHALL issue a share only through the share service (`shares.share`, the
requirement "The share service issues one grant per live document"). Who may
share from the console SHALL be decided by the issuer gate of `POST /grants`
and by nothing else: with caller authentication on, the labels the deployment
names as issuers. No role, the beheerder role included, SHALL give the right
to share. A refused caller SHALL get 403, and no grant and no audit event SHALL
come into being. "Delen" SHALL be shown only to a caller that gate admits.

The share form SHALL default the level to PPL 0 and the expiry to 30 days from
the moment of sharing, and SHALL NOT offer "no expiry".

No page of the console's sharing (the form, the result page, the list of
shares, a refusal) SHALL contain a PII value from a document, including its
original filename: a document SHALL be named "document" and the first eight
characters of its content hash, for every caller.

#### Scenario: The defaults are the least

- **WHEN** an issuer posts the share form for a document with only a recipient
- **THEN** the grant allows no types and expires 30 days later

#### Scenario: A caller who is not an issuer is refused

- **WHEN** a logged-in caller who is not an issuer label opens the share form,
  posts it, opens the list or a share, or revokes a share, whether or not he
  may read the corpus and whether or not he holds the beheerder role
- **THEN** the answer is 403, no grant changes and the audit stream gains no
  event

#### Scenario: The result page opens for the recipient

- **WHEN** an issuer shares a dossier and the recipient, who is on no read
  list, requests each document link of the result page
- **THEN** each answers 200, and after the share is revoked each answers 403

#### Scenario: A filename does not appear

- **WHEN** an issuer shares a document whose filename holds a person's name
- **THEN** the form, the result page, the list of shares and any refusal name
  the document by its hash and none of them contains the filename
