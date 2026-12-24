# console Specification

## Purpose

A screen for reading what the pipeline produced, so that judging the quality of
this system does not require reading its API.

The console exists for one conversation: put a document in front of someone, put
the pseudonymised version next to it, and ask whether it is right. Everything it
does serves that — the corpus is searchable from it, a combination of PII types
is established in it by whoever reads the documents, and a reveal can be
performed from it and is then visible in the same trail as any other.

It is a reader, not a second system. It shows the artefact the pipeline actually
produced rather than what the detectors would say today; it has no
authorisation, keys or audit of its own; and it issues grants only through the
gate, function and audit of `POST /grants`. The rule
that holds it together is not "the console must not reveal" but **the console
must not have a second door**.

## Requirements

### Requirement: The console shows the artefact, never the original

The console SHALL render the text the pipeline produced after pseudonymisation,
with its tokens marked and typed.

It MAY show original values only as the result of the existing grant-gated,
audited reveal endpoint, called with the viewer's own credentials. It SHALL NOT
implement authorisation, key handling or audit of its own for that purpose, and
SHALL present a refusal as a refusal rather than hiding the option that produced
it.

The original concern stands and was stated too broadly. What is wrong is a
console with its OWN way out — its own checks, its own keys, its own route past
the grant. What is not wrong is a person using the same audited door with a
screen instead of `curl`. A refusal shown on screen is the demonstration, not a
failure of it: a department that does not hold the key does not get it from a
prettier page either.

#### Scenario: A document page shows pseudonymised text

- **WHEN** an operator opens a document in the console
- **THEN** the page shows the stored pseudonymised text with each token marked
  and labelled by type, and no original value until a reveal is performed

#### Scenario: A reveal goes through the one door

- **WHEN** an operator reveals from the console
- **THEN** the request reaches the existing reveal endpoint with the operator's
  own credentials, and the same audit record is written as for any other caller

#### Scenario: A refused reveal is shown, not hidden

- **WHEN** the grant does not authorise the caller or the requested types
- **THEN** the page reports the refusal and the text stays pseudonymised

#### Scenario: The console is not mounted without authentication

- **WHEN** the application starts without API authentication configured
- **THEN** the console routes are absent, and requesting one gives 404

### Requirement: A combination is established where the documents are read

The console SHALL let an operator record a combination of PII types with a
reason, and SHALL show, at the moment of recording, in how many documents every
type of that combination occurs.

Establishing which types identify together depends on the population and the
context, so it is the reader's judgement and not the developer's. A rule that
lives only in a file a developer edits is established by nobody.

#### Scenario: Recording a combination shows its reach

- **WHEN** an operator records a combination of two or more types with a reason
- **THEN** it is stored, and the console shows the number of documents carrying
  every type of it

#### Scenario: A combination without a reason is refused

- **WHEN** an operator submits a combination with an empty reason
- **THEN** the console refuses it and says why, and nothing is stored

### Requirement: A browser always lands on a page that works

While the console is mounted, a request that asks for HTML SHALL end on a page,
never on an API error body: a refused request goes to the login page, the root
path goes to the console, and an unknown path goes to the console.

A lock that gives no indication where the key goes is not a lock, it is a wall.

A client that did not ask for HTML SHALL keep receiving the unchanged API error.
A 303 to an HTML form is the wrong answer for a program, which will try to parse
it and report something incomprehensible.

Without the console mounted there is no page to send anyone to, and every
response SHALL stay as it is. Redirecting to a route that answers 404 replaces
the wall with a circle.

#### Scenario: A browser refused on any path lands on the login page

- **WHEN** a request with an HTML `Accept` header is refused for a missing or
  invalid key, on any path
- **THEN** it is redirected to `/console/login`

#### Scenario: The bare hostname opens the console

- **WHEN** a browser requests `/`
- **THEN** it is redirected to the console

#### Scenario: An unknown path opens the console

- **WHEN** a browser requests a path that matches no route
- **THEN** it is redirected to the console

#### Scenario: A resource that does not exist stays a refusal

- **WHEN** a route matches and answers 404 — an unknown document, an unknown
  grant — and the caller asked for HTML
- **THEN** the 404 stands, because it is an answer about what was asked for and
  hiding it behind a redirect makes "does not exist" invisible

#### Scenario: An API client still gets an API error

- **WHEN** a request without an HTML `Accept` header is refused
- **THEN** it receives the unchanged 401 with the JSON body

### Requirement: The login form refuses a wrong key

The login form SHALL check the key against the configured set before storing it,
and SHALL redisplay the form with a reason when it does not match.

Storing an unchecked key produces a cookie that leads nowhere, so a typo becomes
the same dead end as no key at all — with the added confusion of having
apparently logged in.

#### Scenario: A wrong key is rejected at the form

- **WHEN** an operator submits a key that is not in the configured set
- **THEN** the form is shown again with a reason and no cookie is set

#### Scenario: Logging out clears the cookie

- **WHEN** an operator logs out
- **THEN** the cookie is cleared and the next console request goes to the login
  page

### Requirement: The console carries its own assets

The console SHALL serve its fonts and stylesheet from its own origin and SHALL
NOT reference a third-party CDN.

This screen is where wordsworth's claim to sovereignty is demonstrated, and it is
also the screen people inspect. A page that fetches its letters from Google
refutes that claim in the network inspector, whatever the surrounding text says.

The asset subtree SHALL be reachable without a key, because the login page is
itself reachable without a key and a login screen rendered without its letters is
a broken door. The exemption SHALL cover that subtree only.

#### Scenario: No third-party origin appears in a rendered page

- **WHEN** any console page is rendered
- **THEN** it references no font or stylesheet host other than the console's own

#### Scenario: The stylesheet and the file it points at are both served

- **WHEN** the stylesheet is requested and a font URL inside it is followed
- **THEN** both are served, so a packaging regression that ships the CSS without
  the font files is caught

#### Scenario: The exemption is a subtree, not a blanket

- **WHEN** a path outside the asset subtree is requested without a key
- **THEN** it is refused as before

### Requirement: The corpus can be searched from the console

The console SHALL offer a search over the corpus that reports, per hit, its
ranking score and a fragment of the PSEUDONYMISED text, and SHALL offer example
terms to start from.

Searching the pseudonymised index is the claim this project rests on — that
protecting the text does not destroy its usefulness. A claim demonstrated on
invented data is an illustration; the same screen over the real corpus is
evidence.

A fragment SHALL be taken from the stored pseudonymised text, never from a
source document.

#### Scenario: A search reports scores and fragments

- **WHEN** an operator searches for a term
- **THEN** each hit shows its score and a fragment of the pseudonymised text,
  and links to that document

#### Scenario: Example terms are offered as examples

- **WHEN** the search page is shown
- **THEN** it offers terms to start from and does not promise they match, and a
  term with no hits reports that plainly

### Requirement: A document's reveal history is visible without its values

The console SHALL show, for a document, the reveals recorded against it: when,
by whom, under which grant and which types. It SHALL NOT show any revealed
value.

An audit trail nobody looks at is a promise, not a control. Putting it on the
same page as the reveal button is what makes it one.

The history SHALL be shown to a caller on the corpus-read list. It SHALL NOT be
shown to a caller admitted to the page by a share alone: it names every caller
who revealed on the document, which is more than the one document that was
shared with him.

#### Scenario: The trail names types and never values

- **WHEN** a document's reveal history is shown
- **THEN** each entry names the caller, the grant and the types, and contains no
  PII value

#### Scenario: A recipient does not see the trail

- **WHEN** a caller admitted by a share alone opens the page of a document on
  which another caller has revealed
- **THEN** the page shows no reveal history and does not name that caller

### Requirement: An identity comes from a signature, never from a header

When an identity provider sits in front of the application, the caller's identity
SHALL be taken only from a cryptographically verified assertion. A header naming
the user SHALL never be a source of identity.

The readable header and the signed assertion arrive together and look equally
convincing. Only one of them cannot be forged. Trusting the header would make
every path that does not pass the provider — an internal network route, a direct
call to the origin — a way to claim any identity, and those paths exist.

Verification SHALL check the signature against the provider's published keys AND
that the assertion was issued for THIS application. An assertion issued for
another application of the same organisation is not access to this one.

Missing or invalid configuration SHALL yield no identity. It SHALL NOT yield a
warning and an accepted header.

#### Scenario: A forged header grants nothing

- **WHEN** a request carries a header naming a user but no valid signed assertion
- **THEN** no identity is derived from it

#### Scenario: An assertion for another application is refused

- **WHEN** a validly signed assertion names a different audience
- **THEN** it is refused

#### Scenario: Without configuration there is no identity

- **WHEN** the verification is not configured
- **THEN** no identity is derived, and the request is handled as it was before

### Requirement: A verified identity is the caller, unless a key is presented

A verified identity SHALL become the caller recorded in the audit trail.

A credential the caller SENT SHALL take precedence over one that rides along. An
identity provider injects its assertion on every request through it, so without
this order a person behind that provider could never be anything else, and the
way back to a key would exist only on routes that bypass the provider — which
may be exactly the routes they cannot reach. Presenting a key is a deliberate
choice and is honoured; ending that session hands the identity back.

This is not weaker. Both come from the same configured sets, and a forged header
carries no valid key any more than a forged assertion carries a valid signature.

The way to present a key SHALL stay reachable from behind an identity provider.
The login page cannot be behind authentication, so it SHALL use the same
verification as the middleware: when the request carries a verified assertion
the page SHALL send the browser on to `/console` instead of asking for a key,
unless the key form is asked for explicitly with `?key=1`, which SHALL always
show it. A missing or invalid assertion SHALL show the form.

An audit trail that names a shared key answers "which key was used", not "who
looked". The whole point of putting a person in front of the door is that the
trail can name them.

The key SHALL remain the way in wherever no verified identity is present, so that
an installation running without such a provider keeps working unchanged. A screen
that only opens behind one vendor is not sovereign software.

#### Scenario: The audit names the person

- **WHEN** a reveal is performed by a verified identity
- **THEN** the audit record names that identity as the caller

#### Scenario: A presented key wins over an injected assertion

- **WHEN** a request carries both a valid key and a valid assertion
- **THEN** the key's label is the caller

#### Scenario: The key route stays open from behind the provider

- **WHEN** someone behind an identity provider asks for the key form
- **THEN** they get it, and logging in there takes precedence

#### Scenario: Without a provider the key still works

- **WHEN** a request arrives with no verified identity and a valid key
- **THEN** it is accepted, with the key's label as caller, exactly as before

#### Scenario: An identified caller is not asked for a key

- **WHEN** `/console/login` is requested with a verified assertion and without
  `?key=1`
- **THEN** it is answered with a 303 to `/console`

#### Scenario: The key form can always be asked for

- **WHEN** `/console/login?key=1` is requested with a verified assertion
- **THEN** the key form is shown

#### Scenario: No or an invalid assertion shows the form

- **WHEN** `/console/login` is requested with no assertion, or one that fails
  verification
- **THEN** the key form is shown

### Requirement: Grants tied to a key label are named before identities replace them

Turning on identity-based callers SHALL, before it takes effect, report which
existing grants are issued to a key label and therefore authorise nobody once
callers are identities.

Such grants do not become dangerous; they become inert, and an inert grant that
still reads as "active" is a lie in the table. The recipient binding taught this
the expensive way: four grants went quiet and it was noticed afterwards, by
looking.

Reporting SHALL happen before the switch. Re-issuing them to an identity is an
administrator's decision and SHALL NOT happen automatically — moving an
authorisation from a shared key to a person is exactly the judgement a machine
should not make.

#### Scenario: The switch names what it will make inert

- **WHEN** identity-based callers are about to be enabled
- **THEN** the grants issued to key labels are reported first

#### Scenario: Nothing is re-issued on its own

- **WHEN** identity-based callers are enabled
- **THEN** no grant is created, changed or moved to an identity

### Requirement: Deleted and superseded documents are hidden unless asked for

The console document list SHALL hide documents whose state is `deleted`, and
superseded copies, by default. The list SHALL offer an explicit toggle that
shows them.

A deletion keeps the document's row, so a cleaned-up corpus shows mostly what
was removed and buries what is worth reading. Showing the hidden documents is
a choice the reader makes, not what they get when they say nothing.

A list that is hiding documents SHALL say so, with one total. A list that
silently leaves rows out reads as the whole corpus.

The console search page SHALL NOT show a hit for a deleted or superseded
document and offers no toggle for it: deletion and superseding already remove
the index entry, so the rule there only guards against a stale entry.

Opening a single document by its id is not affected for a caller on the
corpus-read list: that is an explicit request for that document. A caller who
is admitted by a share alone SHALL be refused a hidden document with 403: a
share is on a live document or it is nothing.

#### Scenario: The list hides deleted and superseded documents

- **WHEN** an operator opens `/console` and the corpus holds a live, a deleted
  and a superseded document
- **THEN** only the live document is listed, the total counts only live
  documents, and the page says documents are hidden

#### Scenario: The toggle shows them on the list

- **WHEN** the operator turns the toggle on
- **THEN** the deleted and the superseded document are listed too, with their
  state

#### Scenario: Search never shows a hidden document

- **WHEN** the search index holds a stale entry for a deleted document
- **THEN** the hit is not shown, and search offers no toggle to show it

#### Scenario: A list with nothing hidden does not claim otherwise

- **WHEN** the list shows a corpus without deleted or superseded documents
- **THEN** it shows no notice that documents are hidden

#### Scenario: A deleted document can still be opened by id

- **WHEN** an operator requests `/console/documents/{id}` for a deleted document
- **THEN** the page answers as it did before this change

#### Scenario: A hidden document is not opened through a grant

- **WHEN** a caller who is not on the corpus-read list holds an active grant
  on a superseded copy and requests `/console/documents/{id}` for it
- **THEN** the answer is 403

### Requirement: Declared combinations stand behind corpus read

The console page that lists the declared combinations and the action that
records one SHALL require corpus read, as every other console page that shows
the corpus does. The page shows in how many documents a combination occurs,
and a recorded combination appears on every document page. A caller who is not
on the corpus-read list SHALL get the 403 page, and his submission SHALL store
nothing and change no existing declaration.

#### Scenario: A caller on no list does not see the combinations

- **WHEN** an authenticated caller who is not on the corpus-read list opens
  `/console/combinations`
- **THEN** the answer is 403

#### Scenario: A caller on no list cannot declare or overwrite one

- **WHEN** that caller submits a combination, new or with the types of an
  existing declaration
- **THEN** the answer is 403, nothing is stored, and the existing declaration
  keeps its reason and the name of who declared it

#### Scenario: A reader declares as before

- **WHEN** a caller on the corpus-read list records a combination with a reason
- **THEN** it is stored and the page shows its reach

### Requirement: The console starts on a dossier

The console home SHALL let the reader choose a dossier, showing for each its
number of live documents and topics, and SHALL open that dossier directly when
the installation has exactly one. The dossier page SHALL offer a question box
that searches that dossier, the dossier's topics with a link that searches within
each, and its live documents. Deleted and superseded documents SHALL be hidden as
the hidden-documents rule of the console requires.

#### Scenario: One dossier opens directly

- **WHEN** an operator opens `/console` on an installation with one dossier
- **THEN** they land on that dossier's page

#### Scenario: The dossier page offers the three ways in

- **WHEN** an operator opens a dossier page
- **THEN** it shows a question box scoped to the dossier, its topics with search-within links, and only its live documents

#### Scenario: An unknown dossier is named

- **WHEN** an operator opens `/console/dossier?dossier=<name>` for a name that does not exist
- **THEN** the answer is 404 and lists the dossiers that do

#### Scenario: A dossier name is free text

- **WHEN** an operator opens the page of a dossier whose name contains a slash or a space
- **THEN** that dossier's page is shown, because the dossier is addressed by the `dossier` query parameter

### Requirement: A caller sees what was shared with him

The console SHALL offer a page, "Gedeeld met mij", to every logged-in caller,
listing the documents shared with that caller and no other document. A
document SHALL be listed only while a grant on it counts as a share for this
caller: active, not expired, scoped to that document, on a live document. The
page SHALL list all of them, with their number, and SHALL say so when there are
none. It SHALL show the name the caller is logged in under, because a share
names its recipient exactly and a recipient who logged in under another name
sees an empty page.

Each row SHALL link the console page of that document. The page SHALL NOT show
a document shared with somebody else, nor how many documents the corpus holds.

#### Scenario: The list shows only live, shared documents

- **WHEN** a caller holds an active grant on document A, a revoked grant on B,
  an expired grant on C, an active grant on a deleted document, an active grant
  on a superseded copy, and a grant without a document scope
- **THEN** "Gedeeld met mij" lists A and nothing else

#### Scenario: Two grants on one document are one row

- **WHEN** a caller holds two active grants on document A, or a revoked grant
  and a newer active one
- **THEN** "Gedeeld met mij" lists A once

#### Scenario: Somebody else's share is not listed

- **WHEN** document D is shared with one caller and a third caller opens
  "Gedeeld met mij"
- **THEN** the third caller's page lists nothing and says so

#### Scenario: A refusal points to the page

- **WHEN** a logged-in caller who is not on the corpus-read list opens
  `/console` in a browser
- **THEN** the answer is the 403 page, and it links "Gedeeld met mij"

### Requirement: A recipient's document page shows that document and nobody else

When a caller is admitted to a document page by a share and not by the
corpus-read list, the page SHALL show the document's pseudonymised text, its
state, its type counts and the caller's own grants on it. It SHALL NOT show
grants issued to other recipients, the reveal history, the declared
combinations or the feedback form. It SHALL NOT carry a link that answers 403
for this caller.

The page, its title and the "Gedeeld met mij" list SHALL NOT show such a
caller the document's original filename. They SHALL name the document by the
word "document" and the first eight characters of its content hash. A filename
is not pseudonymised, and filenames of Woo files often hold names.

A caller on the corpus-read list SHALL see the page as before, filename
included, also when a document was shared with him as well.

#### Scenario: Another recipient's grant is not shown

- **WHEN** document D is shared with two recipients and one of them opens its
  page
- **THEN** the page shows his own grant and not the other recipient's name or
  grant

#### Scenario: A recipient does not see the filename

- **WHEN** a document whose filename holds a person's name is shared with a
  caller who is not on the corpus-read list, and he opens "Gedeeld met mij" and
  the document's page
- **THEN** neither page, title included, contains the filename; both name the
  document by its hash, and a reader on the list still sees the filename

#### Scenario: No link on the recipient's pages is a dead end

- **WHEN** a recipient opens "Gedeeld met mij" and then a shared document's
  page
- **THEN** every link on both pages answers below 400 for him

#### Scenario: A reader on the list keeps the full page

- **WHEN** a caller on the corpus-read list opens a document that was also
  shared with him
- **THEN** the page shows every active grant and the reveal history, as before

### Requirement: The console shares and shows what the recipient can open

The console SHALL offer "Delen" on the document, topic and dossier pages to a
caller who may issue grants, and SHALL NOT offer it to anyone else. Sharing
from the console SHALL go through the same gate, the same issue function and
the same audit as `POST /grants`. The console SHALL add no widening: a share
may only narrow what `POST /grants` allows.

After sharing, the console SHALL show a result page naming the recipient
exactly as stored, the number of grants issued, and per document a link to its
console page and, where a redacted PDF can exist, to that PDF. The page SHALL
say that the recipient must be logged in under exactly that name, and that
values above PPL 0 are revealed under the recipient's own login. The links
SHALL be ones the recipient can open; that rests on the recipient's right to
read a shared document (change `share-recipient-read`).

The console SHALL list the shares, the most recent 200 with the total, and
SHALL let an issuer revoke one from its page.

A refusal SHALL be a page a person can act on. When sharing a topic fails
because the index is unreachable, a browser SHALL get an HTML page with the
form and the message. When a caller who may read the corpus is refused because
he is not an issuer, the page SHALL say that, and SHALL NOT tell him he is not
on the read list.

#### Scenario: The result page lists what was shared

- **WHEN** an issuer shares a dossier from the console
- **THEN** the result page states the recipient and the number of grants, and
  lists every shared document with a link to its page

#### Scenario: The recipient opens a link from the result page

- **WHEN** the recipient, who is not on the corpus-read list, requests a
  document link taken from the result page
- **THEN** the answer is 200, and 403 after the share is revoked

#### Scenario: A document without a redacted PDF says so

- **WHEN** a shared document has no box map
- **THEN** the result page links its console page and says there is no
  redacted PDF yet, instead of a link that answers 409

#### Scenario: Delen is offered only to an issuer

- **WHEN** a caller who may read the corpus but is not an issuer label opens a
  document, a topic list or a dossier
- **THEN** the page offers no "Delen", and requesting the share form directly
  answers 403

#### Scenario: A reader who is not an issuer is told the right thing

- **WHEN** a caller on the corpus-read list who is not an issuer label requests
  the share form in a browser
- **THEN** the answer is 403 with a page that names him and says he may not
  share, and that does not say he is missing from the read list

#### Scenario: The index is unreachable, in a browser

- **WHEN** an issuer shares a topic from the form while the index cannot be
  reached
- **THEN** the answer is 503 as an HTML page showing the form and the message
  that nothing was shared

### Requirement: The share routes stand behind the grant gate and pause under maintenance

All five share routes (`GET /console/share`, `POST /console/share`,
`GET /console/shares`, `GET /console/shares/{share_id}`,
`POST /console/shares/{share_id}/revoke`) SHALL be decided by the issuer gate
of `POST /grants` and by nothing else; no role SHALL give the right to share.
"Delen" SHALL be offered by asking that same gate. A refused caller SHALL get
403 and no grant and no audit event SHALL come into being. While maintenance
is on, the two POSTs SHALL answer 503 and issue or revoke nothing.

#### Scenario: A reader or beheerder who is not an issuer is refused

- **WHEN** a logged-in caller who is not an issuer label, whether on the
  corpus-read list or holding the beheerder role, calls any of the five routes
- **THEN** the answer is 403, no grant exists and the audit stream gained no
  event

#### Scenario: Maintenance pauses sharing

- **WHEN** maintenance is on and an issuer posts a share or a revoke
- **THEN** the answer is 503 and no grant or event is written

### Requirement: Share pages name a document by its hash, never its filename

The form, the result page, the list of shares and every refusal SHALL name a
document by the word "document" and the first eight characters of its content
hash, for every caller, and SHALL contain no PII value from a document,
including its filename.

#### Scenario: A filename does not appear

- **WHEN** an issuer shares a document whose filename holds a person's name
- **THEN** none of those pages contains the filename
