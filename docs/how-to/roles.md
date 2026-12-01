---
status: current
last_reviewed: 2026-09-19
---

# Rollen: wie ziet welke PII

Een rol is **een naam plus een verzameling PII-types**. Verder niets.

De **scope** — dit document of alles — zit niet in de rol maar in de grant, dus
je kiest hem bij het *toekennen*. Dezelfde rol kan aan de een gegeven worden
voor één document en aan de ander voor alles. Zat de scope in de rol, dan waren
"HR voor dit dossier" en "HR voor alles" twee rollen die morgen uit elkaar
lopen.

## Waarom een rol een ding is en geen sjabloon

Het verschil zit in wat er gebeurt als je hem uitzet.

Een **sjabloon** zou bij het toekennen de types naar de grant kopiëren. Die
grant leeft daarna zijn eigen leven. Een rol uitzetten is dan een opruimactie —
elke uitgegeven grant terugvinden en intrekken, met een tijdvenster erin,
precies op het moment dat je er geen wilt. En een rol inperken verandert niets
aan wat al is uitgegeven: je denkt dat je iets hebt dichtgezet en dat is niet zo.

Als **ding** wordt de rol opgelost op het moment dat `authorize()` beslist. Uit
is uit, onmiddellijk, en er verandert geen enkele grant. Dat laatste staat in
`test_switching_a_role_off_stops_a_reveal_that_was_working`: eerst onthult hij,
dan gaat de rol uit, dan geeft dezelfde grant 403 — en de grant staat nog op
`ACTIVE`.

## Een rol maken

In de console: **rollen** → naam invullen → types aanvinken → *Maak rol*. De
aanvinklijst komt uit het typeregister (`pii_categories`), met de AVG-grondslag
erbij — Art. 6, 9 en 10 zijn niet dezelfde beslissing.

Of over de API:

```sh
curl -XPOST $API/roles -H 'content-type: application/json' \
  -d '{"name":"HR","allowed_types":["PERSON","EMAIL"]}'
```

## Een rol toekennen

Een grant noemt **precies één** bron voor zijn types: een eigen lijst, een PPL,
of een rol. Twee bronnen voor één antwoord is hoe autorisatiefouten ontstaan.

```sh
# per document
curl -XPOST $API/grants -H 'content-type: application/json' \
  -d '{"recipient":"iemand@gemeente.nl","role":"HR","document_id":"<uuid>"}'

# globaal — alleen op naam van de beheerdersrol
curl -XPOST $API/grants -H 'content-type: application/json' \
  -d '{"recipient":"iemand@gemeente.nl","role":"beheerder"}'
```

### De ongescopete grant draagt een naam

Een grant zonder `document_id` onthult op **elk** document.
`WORDSWORTH_ALLOW_GLOBAL_GRANTS` weigert die, en dat blijft zo. De uitzondering
is de beheerdersrol: een ongescopete grant mag wanneer hij die rol noemt.

De twee alternatieven waren slechter. De vlag omzetten opent hem voor *élke*
ongescopete grant, voor iedereen — de hardening terugdraaien om hem voor één
iemand te openen. Per document een grant uitgeven is 791 stuks, en morgen meer.
Nu draagt de uitzondering de naam van wie hem krijgt, en zegt het auditspoor
achteraf dát er een uitzondering gold (`global_by_role`) en onder welke rol.

## Breakglass

```sh
curl -XPOST $API/roles/HR/deactivate -H 'content-type: application/json' \
  -d '{"reason":"sleutel gelekt"}'
```

Een reden is **verplicht**. Een noodrem zonder reden is een schakelaar waarvan
niemand later kan navertellen waarom hij overging, en dit is precies het moment
waarop dat uitmaakt. Terugzetten (`/activate`) vraagt er ook een: terugzetten is
net zo goed een besluit.

Elke wijziging aan een rol — aanmaken, inperken, uitzetten, aanzetten — komt in
het **sleutel-levensloopspoor** (`key_lifecycle`), waar grants en
sleutelrotaties ook staan. Niet in de document-hashketen: die is de
toestandsmachine van één document, en een rol raakt er duizend. De stand ná de
wijziging staat erbij, zodat uit de stroom zelf te reconstrueren is wat een rol
op enig moment toestond. De console schrijft hetzelfde record als de API — twee
wegen naar dezelfde handeling met één spoor eronder is hoe een spoor gaten
krijgt.

Wat er eerder onthuld is, verandert hierdoor niet. Dat is gebeurd en staat in
het spoor. **"Vanaf nu niet meer" is iets anders dan "is nooit gezien"** — de
console zegt dat er met zoveel woorden bij.

## De beheerdersrol

`wordsworth-init` maakt hem aan bij de installatie, met alle types die het
register kent. Mark, 2026-09-17: *"er is altijd 1 (super)admin bij het
aanmaken/installeren van de app, die bepaalt de RBAC."* Die eerste rol komt dus
niet uit het rollenstelsel — zoals een root-account niet door een
gebruikersbeheerder wordt aangemaakt.

Een bestaande beheerdersrol wordt **niet overschreven**. Zou elke uitrol hem
terugzetten op "alles", dan was een ingeperkte of uitgezette beheerdersrol één
deploy lang geldig — het tegenovergestelde van een breakglass.

"Alles zien" is daarmee een rol en geen pad langs `authorize()`. Elke onthulling
door een beheerder is een gewone, geauditeerde onthulling, en uitzetten werkt
ook op hem. Een bijzondere route voor beheerders is de tweede deur die dit
project nergens heeft — en het is de deur die het meest gebruikt wordt en het
minst bekeken.

## Groepen (keycloak-groups-to-roles)

Een organisatie beheert mensen vaak in groepen bij de identiteitsprovider, niet
per persoon. `GET/PUT/DELETE /group-roles` (dezelfde poort als `/roles`, ook een
sectie op deze consolepagina) koppelt een groep aan een rol: elk lid van die
groep **houdt** die rol, net als de ontvanger van een grant die hem noemt — en
precies zo lang die rol actief is. Een rol uitzetten sluit dus ook elke groep
die hem noemt, onmiddellijk; `PUT` op een onbekende rol is 404.

```sh
curl -XPUT $API/group-roles/hr-afdeling/HR
curl -XDELETE $API/group-roles/hr-afdeling/HR
```

In onderhoudsmodus antwoorden de rol- en groep-rol-schrijfacties — de
API-routes hierboven én de rollen-sectie van de console — met 503 en
`Retry-After: 60`; de consolepagina's zelf blijven bereikbaar
([maintenance mode](../reference/architecture.md#maintenance-mode)).

`caller_holds_role` beslist nu over twee bronnen — een grant op naam, of een
groep op de verzekerde aanmelding — met dezelfde regel voor beide: eerst wordt
gecontroleerd of de rol bestaat en actief is, pas dan wie hem houdt. Dit gebruikt
alleen de delete-poort (`beheerder`); geen andere poort beslist via een rol.

**Een groep opent nooit een onthulling.** Een grant blijft op naam van de
ontvanger — `authorize()` kijkt niet naar groepen en niet naar
`caller_holds_role`. Een groep die op `beheerder` staat, maakt de ongescopete
grant uit `roles.md`'s eigen voorbeeld dus niet opeens een sleutel voor iedereen
in die groep: wie wil onthullen heeft nog steeds een grant nodig die hém met
naam noemt.

**Alleen de aanmelding, nooit een sleutel of de consolecookie.** De groepen
komen uit het `groups`-veld van de geverifieerde aanmelding (Keycloak's
group-membership mapper, zie [access-identity](access-identity.md)) — nooit uit
een header, nooit uit een niet-ondertekend veld. Wie met een API-sleutel of de
consolecookie binnenkomt, draagt geen groepen, ook niet als er een geldige
aanmelding met groepen meelift: **geen groepen; gebruik een persoonlijke grant
of label.**

## Wat hier niet woont

**Wie iemand is.** Dat komt uit de aanmelding: nu Cloudflare Access (het
geverifieerde e-mailadres is het callerlabel), later mogelijk Keycloak. Deze
laag kent alleen namen die daarvandaan komen, zodat de dag dat rollidmaatschap
ergens anders vandaan komt, alléén dat punt verandert en niet de beslissing.

Zie ook [grants](grants.md), [api-auth](api-auth.md) en
[deleting documents](deleting-documents.md) — die laatste leunt op precies
deze rol om te bepalen wie mag verwijderen.
