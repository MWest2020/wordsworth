---
status: draft
last_reviewed: 2027-01-01
---

# Gedeelde anonimiseringsbasis voor Wordsworth en Lantri (ontwerpnotitie)

Mark, 1 januari 2027: "we need a shared anonymization base, for when we work on
one base, the other benefits". Deze notitie zet op een rij wat beide producten
nu aan persoonsgegevens herkennen, welke drie routes er zijn naar één basis, en
welke route ik aanraad, met een migratieplan in stappen. Er verandert nog geen
code. Lantri is de repo `MWest2020/theauditflow` (werknaam); daar staat een
korte verwijzing naar deze pagina (`docs/explanation/shared-anonymisation.md`).

Deze notitie verandert geen belofte van Wordsworth en is daarom geen
OpenSpec-voorstel. De stappen die wél een belofte veranderen (wat er
geanonimiseerd wordt) krijgen elk hun eigen change; zie het plan.

## 1. Feiten

### Hoe het nu zit

- **Eén model, twee instanties.** Beide draaien hetzelfde image
  `ghcr.io/mwest2020/openanonymiser-light:v1.3.0@sha256:be403e88…`, elk een
  eigen instantie (homelab `cluster-config/infra/openanonymiser/openanonymiser.yaml:40`
  en `cluster-config/infra/lantri/recogniser.yaml:31`). In dat image staan alle
  patroonherkenners uit, op MAC-adres na (`OpenAnonymiser_light/src/api/plugins.yaml`).
  De service levert dus alleen modeluitvoer: spaCy `nl_core_news_lg` plus GLiNER
  `urchade/gliner_multi_pii-v1` (drempel 0,45).
- **Verschillend gebruik.** Wordsworth vraagt `/api/v1/anonymize` zonder
  entiteitfilter en neemt alle types over (`src/wordsworth/openanonymiser_driver.py:126-143`,
  `:187-203`). Lantri vraagt `/api/v1/analyze` en houdt alleen `PERSON` en
  `STREET_ADDRESS` (`src/theauditflow/masking/detector.py:24`, `:77`).
- **Alles wat deterministisch is, zit per product in eigen code**: patronen,
  validatie, lijsten, normalisatie. Lantri's patronen zijn in december
  overgenomen uit Wordsworth `detectors.py` (MIT) en daarna in Lantri verbeterd
  (theauditflow `docs/reference/dependencies.md:25-29`). Sindsdien lopen ze
  uit elkaar.
- **Herkomst OpenAnonymiser.** `MWest2020/OpenAnonymiser_light` is een fork van
  een repo van de vorige werkgever, EUPL-1.2, met commits van drie andere
  auteurs. Laatste commit 11 augustus 2026. Het image-tag `v1.3.0` is gemaakt op
  11 augustus 2026 (GHCR); de git-tag `v1.3.0` is van 13 januari 2026 en 76
  commits ouder. De tag zegt dus niet welke broncode er draait.

### Gemeten drift (1 januari 2027)

Negen synthetische strings door de huidige patroonlaag van beide producten op
`main`, en door de (uitgezette) BSN- en postcoderegels van OpenAnonymiser ter
vergelijking. Script: los, niet in een repo; de waarden zijn verzonnen, met
geldige controlecijfers.

| Invoer | Wordsworth | Lantri | OpenAnonymiser (uit) |
|---|---|---|---|
| `123456782` | BSN | BSN | BSN |
| `123.456.782` | — | BSN | — |
| `1234 56 782` | — | BSN | — |
| `123-456-782` | — | — | BSN |
| `NL91ABNA0417164300` | IBAN | IBAN | (uit) |
| `NL91 ABNA 0417 1643 00` | — | IBAN | (uit) |
| `Kerkstraat 12, 1404 GZ` | POSTCODE (straat via deny-lijst) | ADDRESS + POSTCODE | POSTCODE |
| `06-12345678` | — (alleen model) | PHONE | (uit) |
| `A.C. van Vos` | — (alleen model) | PERSON | — |

Drie BSN-implementaties, drie verschillende verzamelingen spellingen. Drie
voorbeelden van hetzelfde werk dat twee keer gedaan is, of maar één keer:

1. **BSN-spellingen (#669, 1 januari).** Wordsworth vindt een BSN met punten
   sindsdien terug op de PDF-pagina (`src/wordsworth/locate_patterns.py:114-124`),
   maar de detector (`src/wordsworth/detectors.py:12`) vindt zo'n BSN in de
   tekst niet. Lantri vindt hem wel, maar niet de spelling met streepjes, die
   Wordsworth bij het terugvinden wel kent.
2. **Eén waarde, één vervanging.** Wordsworth normaliseert een waarde per type
   voor hij een token krijgt (`src/wordsworth/normalization.py:34-42`, profiel
   `n1`, september): `123.456.782` en `123456782` krijgen hetzelfde token.
   Lantri normaliseert voor elk type alleen op NFKC, hoofdletters en witruimte
   (`src/theauditflow/masking/placeholders.py:75-79`). Nagemeten: één BSN in
   twee spellingen geeft in Lantri twee placeholders (`[BSN-NXXXY04D5F]` en
   `[BSN-NV7J010F7K]`), en `1404 GZ` / `1404GZ` ook. Het model ziet dan twee
   nummers waar er één is. Dat is geen lek, wel een fout die Wordsworth al
   opgelost had.
3. **Verschoven offsets van OpenAnonymiser.** De service haalt witruimte
   vooraan weg voor hij analyseert. Lantri corrigeert dat in de adapter en
   controleert elke span tegen de tekst (`src/theauditflow/masking/detector.py:98-106`,
   test `tests/test_masking.py:468`). Wordsworth vervangt op waarde in plaats
   van offset (`src/wordsworth/pseudonymizer.py:273-290`) en vond de verschuiving
   pas in meting 09 (#605). Hetzelfde probleem, twee keer opgelost, op twee
   manieren.

## 2. Inventaris

Bestand:regel relatief aan de repo-root van het product. WW = Wordsworth,
LAN = Lantri (theauditflow). "Model" = OpenAnonymiser.

| Vermogen | Wordsworth | Lantri | Techniek | Taal | Tests |
|---|---|---|---|---|---|
| BSN | `src/wordsworth/detectors.py:12`, `:43-47`: 9 cijfers aaneen | `src/theauditflow/masking/patterns.py:158`, `:203-207`: aaneen, 3.3.3 met punten, 4 2 3 met spaties | regex + elfproef | — | WW `tests/test_detectors.py:4-31`; LAN `tests/test_masking.py:73` |
| IBAN | `detectors.py:14`, `:50-56`: aaneen | `patterns.py:160`, `:210-219`: aaneen of in groepen van vier | regex + mod-97 | — | idem |
| E-mail | `detectors.py:15` | `patterns.py:161` (strengere randen) | regex | — | idem |
| Postcode, postbus blijft staan | `detectors.py:31`, `:40`, `:59-67`: hoofdletters, spatie optioneel | `patterns.py:165-167`, `:222-223`: plus huisnummer erachter in één span; SA/SD/SS uitgesloten | regex + context | NL | WW `tests/test_detectors.py:58-95` |
| Straat + huisnummer | `lists/deny.json:11-16` (LOCATION, 11 achtervoegsels, bewust zonder ring/baan/pad/hof/park) | `patterns.py:170-179` (ADDRESS, 31 achtervoegsels, tot twee woorden ervoor, ook Engelse adressen) | regex | WW NL; LAN NL + EN | WW `tests/test_detection_lists.py:171`; LAN `tests/test_masking.py:73` |
| Telefoon | geen patroon; alleen model (meting 09: R 0,37, na lijsten 0,74) | `patterns.py:182-185`, `:226-228`: NL en internationaal | regex + telling cijfers | NL + intl | LAN `tests/test_masking.py:73` |
| Webadres | `lists/deny.json:17` elk webadres als URL; `lists/allow.json:273` 4 regels, host blijft heel | `patterns.py:187-190`: alleen een URL met een persoon in het pad | regex | — | WW `tests/test_detection_lists.py` |
| Initialen + achternaam | geen patroon; alleen model | `patterns.py:196-200` (na de held-out meting van 26 december) | regex | NL | LAN `tests/test_masking_eval.py:26-31` |
| Naam met tussenvoegsel | `src/wordsworth/particle_names.py:30-32`, `:86-97`: voornaam uit gazetteer (`src/wordsworth/data/voornamen.json`, 12 namen) + 6 tussenvoegsels + achternaam | alleen binnen het initialen- en straatpatroon, 18 tussenvoegsels (`patterns.py:196`) | gazetteer + regex | NL | WW `tests/test_particle_names*.py` (4 bestanden) |
| Rol- en voornaamwoorden zijn geen persoon | `lists/allow.json:137` (PERSON, 12 regels, elk met reden) | `src/theauditflow/masking/never_defaults.py:277-323` (227 termen, bevroren, geen namen) | lijst | WW NL; LAN NL + EN | LAN `tests/test_masking.py:128` |
| Plaatsen en overheden zijn geen PII | `src/wordsworth/public_names.py:29`, `lists/public-names.json` (12 provincies, 349 gemeenten, 2.361 woonplaatsen, 197 landen, 1.631 organen), `public_names_guard.py:72` | niet nodig: vraagt LOCATION en ORGANIZATION niet op | lijst + context | NL | WW `tests/test_public_names*.py` (6 bestanden) |
| Eigen lijsten | `src/wordsworth/detection_lists.py`: allow/deny per type in git, reden verplicht, hash in het audit-record | `src/theauditflow/masking/dictionary.py`: woordenboek per workspace (klant voert in, RE2, max 500) en een never-lijst per workspace | lijst | — | WW `tests/test_detection_lists.py` (22), `tests/test_allow_list_veiligheid.py` (8) |
| Model (NER) | `openanonymiser_driver.py:96-115`: chunks op regelgrens, gelijktijdig, alle types | `detector.py:22-23`, `:44-59`, `:71-109`: chunks van 4.000 met 200 overlap, één retry, elke span gecontroleerd | spaCy + GLiNER via HTTP | NL | WW `tests/test_openanonymiser_driver.py`, `tests/test_anonymize_chunking.py`; LAN `tests/test_masking.py:468-514`, `:545` |
| Normalisatie van een waarde | `normalization.py:34-74`: BSN, postcode, hoofdletters, datum; profiel `n1` | `placeholders.py:75-79`: één regel voor alle types | code | — | WW `tests/test_normalization.py` |
| Waarde terugvinden op de PDF | `locate_patterns.py:100-142`: elke spelling van BSN, postcode, datum | n.v.t. (geen PDF-uitvoer) | regex | — | WW `tests/test_box_same_token.py`, `tests/test_box_every_spelling*.py` |
| Overlap samenvoegen | lagen na elkaar: patronen eerst, model op de al vervangen tekst (`openanonymiser_driver.py:255-286`) | alle lagen op de originele tekst, overlap wordt één placeholder over de unie (`src/theauditflow/masking/mask.py:165-238`) | code | — | LAN `tests/test_masking.py:137` |
| Vervanging | `[TYPE]` onomkeerbaar, of `[TYPE:hash8]` met versleutelde mapping (`pseudonymizer.py:47`) | `[TYPE-CODE]`, HMAC per workspace, geen opgeslagen map (`placeholders.py:1-7`) | — | — | productspecifiek |
| Controle voor verzending | n.v.t. | `src/theauditflow/masking/guard.py`: patronen en woordenboek opnieuw over elk uitgaand verzoek | code | — | LAN `tests/test_masking.py:412` |
| AVG-categorie per type | `src/wordsworth/pii_categories.py:28-46` | — | tabel | — | WW `tests/test_pii_categories.py` |
| Evaluatie | meting 09 (29 gepubliceerde Woo-documenten, gold als offsets en hashes), metingen 07/08 (over-detectie), box-map dry run | eval 26 dec (1.000 namen, span-lek), 29 dec (round trip via de API), 30 dec (5 + 5 scans) | — | — | zie §4 |

Wat **niet** gedeeld hoeft te worden: de vervanging en placeholders, de
mapping store, de PDF-boxen, de controle voor verzending, het woordenboek per
workspace en de AVG-tabel. Die horen bij het product. Wat **wel** gedeeld kan
worden: validatie en patronen, normalisatie met de bijbehorende spellingen,
de lijsten als data, de client voor OpenAnonymiser, en een testset.

## 3. Opties

### (a) Alle gedeelde herkenning in OpenAnonymiser zelf

De patroonherkenners bestaan daar al (BSN, IBAN, postcode, telefoon, datum,
kenteken, KvK, btw), maar staan uit. Aanzetten, verbeteren naar de beste regel
van beide producten, en beide producten laten hun eigen patroonlaag vallen.

- **Moeite: L.** Presidio-herkenners per type herschrijven en testen in een
  image van ~3 GB met GLiNER; de release loopt via een handmatige retag-workflow.
- **Risico: hoog.** Wordsworth eist dat de deterministische laag eerst draait,
  ook zonder service (`DeterministicAnonymizer`, `src/wordsworth/anonymizer.py:33-46`),
  en Lantri's controle voor verzending draait patronen in-process over elk
  uitgaand verzoek; die zou dan per verzoek een netwerkaanroep worden.
  Normalisatie en het terugvinden op de PDF kunnen sowieso niet in een service.
  Een uitval van de service raakt dan ook de laag die nu altijd werkt.
- **Hoe een fix bij beide komt:** nieuw image, digest bumpen in twee
  homelab-manifests. Eenvoudig, maar alleen voor het deel dat in een service past.
- **Versies:** image-digest. De tag-herkomst klopt nu al niet (§1).
- **Licentie:** EUPL-1.2, met andere auteursrechthebbenden in de geschiedenis
  en een upstream bij de vorige werkgever. Over HTTP is dat geen probleem voor
  MIT-Wordsworth (niet gelinkt), maar nieuw werk in deze fork is werk in een
  codebase die niet helemaal van Mark is, en niets ervan kan terug naar een
  MIT-pakket.
- **Uitrol:** alleen image-bumps; wel meer CPU per aanroep.
- **Lantri-regels:** geen probleem (Engels, geen normtekst); het image draait
  "unmodified", zoals Lantri's eigen documentatie nu belooft
  (theauditflow `docs/reference/dependencies.md:31`). Die belofte zou vervallen.

### (b) Een gedeeld Python-pakket (`nl-pii-core`)

Een eigen repo `MWest2020/nl-pii-core`, MIT, met alleen pure functies die
spans teruggeven (type, begin, eind), nooit vervangen:

- validatie en patronen (BSN in elke spelling, IBAN, e-mail, postcode met
  postbus en huisnummer, telefoon, straat + huisnummer NL/EN, webadres,
  initialen, naam met tussenvoegsel);
- normalisatie per type **en** de spellingen die daarbij horen, in één module:
  detectie, normalisatie en terugvinden gebruiken dan dezelfde regel (de les
  van #669);
- lijsten als data, elke regel met reden: tussenvoegsels, voornamen,
  rolwoorden NL/EN, publieke namen;
- een synthetische testset (§4);
- een `RULESET`-versie (`nlpii-1`, `nlpii-2`, ...) die elk product vastlegt
  waar het nu zijn eigen versie vastlegt: Lantri in het maskeringsrapport
  (`src/theauditflow/masking/apply.py:119`), Wordsworth naast `norm_version`
  en `lists_hash` (`src/wordsworth/pseudonymizer.py:186`, `:271`).

- **Moeite: M** voor het pakket, plus per product een overstap.
- **Risico: middel.** Een nieuwe versie kan stilletjes gedrag veranderen in het
  andere product. Daartegen: exacte pin, `RULESET`-bump bij elke
  gedragswijziging, de gedeelde testset en de evaluatiecijfers per product (§4).
- **Hoe een fix bij beide komt:** fix en testgeval in `nl-pii-core`, release,
  per product een PR die de nieuwe versie binnenhaalt en zijn eigen evaluatie
  draait. Twee kleine PR's, geen herschrijving.
- **Versies:** semver van het pakket; `RULESET` voor gedrag.
- **Licentie:** MIT, want Wordsworth mag geen EUPL linken (`CLAUDE.md`, "MIT").
  Lantri (EUPL-1.2) mag MIT-code opnemen met behoud van de notice; dat doet het
  nu al. Lantri's eigen toevoegingen (patterns-2, never-defaults) gaan alleen
  naar MIT als Mark, als auteur, dat goedvindt (vraag 2). Niets uit
  OpenAnonymiser: alleen concepten, opnieuw geschreven.
- **Uitrol:** geen nieuwe service, geen clusterwijziging; elk product bouwt een
  nieuw image zoals nu.
- **Lantri-regels:** pakketcode en -documentatie in het Engels, geen vermelding
  van AI, geen normtekst (de testset bevat alleen verzonnen zinnen). Wordsworth:
  bestanden ≤ 200 regels, `uv`, geen stille fallbacks.

### (c) Mix: pakket voor alles wat deterministisch is, service alleen voor het model

(b), plus afspraken over de modellaag: OpenAnonymiser blijft ongewijzigd en
alleen model (geen herkenners aan, dus geen dubbele detectie); beide
instanties draaien altijd hetzelfde digest, via één gedeeld kustomize-component
in homelab (elk product houdt zijn eigen instantie en namespace); de client
voor OpenAnonymiser (chunks met overlap, witruimte-correctie, spancontrole, één
retry, fail-closed) zit in het pakket; en het modeldeel van de testset draait
tegen beide instanties.

- **Moeite: M**, iets meer dan (b) door de client en het homelab-component.
- **Risico: middel**, als (b); een model- of imagewijziging wordt zichtbaar in
  de testset voordat een product het merkt.
- **Hoe een fix bij beide komt:** patronen en lijsten via het pakket;
  modelinstellingen via één digest-bump voor beide instanties.
- **Versies:** `RULESET` + één image-digest.
- **Licentie, uitrol, Lantri-regels:** als (b).

### Samengevat

| | (a) OpenAnonymiser | (b) pakket | (c) mix |
|---|---|---|---|
| Moeite | L | M | M |
| Risico | hoog | middel | middel |
| Werkt zonder service | nee | ja | ja |
| Normalisatie en PDF-spellingen gedeeld | nee | ja | ja |
| Client en offsetfix gedeeld | nee | nee | ja |
| Modellaag gelijk in beide | ja | toeval | afgesproken en getest |
| Licentie | EUPL, gedeelde fork | MIT, eigen code | MIT, eigen code |

## 4. Advies: (c)

Het pakket voor alles wat deterministisch is, OpenAnonymiser ongewijzigd en
alleen voor het model, met één digest voor beide en één client. Reden: het
meeste van wat we verbeteren is deterministisch (de drie voorbeelden in §1 zijn
dat allemaal), dat hoort in-process en zonder service te werken, en alleen een
pakket in Marks eigen MIT-code kan in beide producten.

**Waar het pakket staat.** Een eigen privé-repo. Beide producten nemen een
getagde versie over in hun eigen code (`_vendor/nl_pii_core/`) via een
script, met een `VENDORED.json` (tag, commit, sha256 per bestand). Een test in
elk product controleert die hashes, zodat niemand de overgenomen code ter
plekke aanpast. Waarom overnemen en niet installeren: een privé-repo als
afhankelijkheid vraagt een token in beide image-builds, en de overgenomen code
staat nu gewoon in de diff van elke product-PR, dus een reviewer ziet precies
wat er verandert. Wordt de repo ooit openbaar, dan kan dit een gewone
`uv`-afhankelijkheid met tag-pin worden.

### De gedeelde testset

Zodat een verbetering voor het ene product het andere niet stilletjes breekt.

- `corpus/cases.jsonl` in `nl-pii-core`: per geval `id`, `lang` (`nl`/`en`),
  `text`, `expect` (type, begin, eind), `absent` (wat níet gevonden mag worden),
  `origin` (`wordsworth`, `lantri`, `both`), `reason`, `since` (`RULESET`).
  Alleen verzonnen waarden met geldige controlecijfers; geen documenttekst,
  geen normtekst.
- Eerste vulling uit de bestaande tests van beide (WW `test_detectors.py`,
  `test_normalization.py`, `test_particle_names*.py`, `test_box_same_token.py`,
  `test_public_names_edges.py`; LAN `test_masking.py`, `test_masking_eval.py`)
  plus de negen driftgevallen uit §1. Orde 150 tot 250 gevallen.
- **Drie plekken waar hij draait:**
  1. In de CI van het pakket, tegen het pakket. Een wijziging die een verwacht
     resultaat verandert, faalt, tenzij hetzelfde PR het geval aanpast mét
     reden en `RULESET`-bump. Een geval met `origin` van het andere product
     dat verandert, noemt in het PR welke productevaluatie opnieuw moet.
  2. In elk product, tegen de eigen pijplijn zonder model (WW
     `DeterministicAnonymizer` + lijsten; LAN `Masker.raw_spans` zonder
     recogniser), met een `divergences.yml` per product: de bewuste
     verschillen, elk met reden. Een nieuw verschil staat dan in de diff.
  3. Het modeldeel (`needs: model`) tegen beide OpenAnonymiser-instanties in
     het cluster, bij elke digest-bump en wekelijks. Meldt, blokkeert niet.
- **De cijfers die per product moeten blijven, bij elke versie-bump:**

| Product | Cijfer | Nu | Bron |
|---|---|---|---|
| Lantri | geplante waarden heel in een verzoek (round trip via de API) | 0 van 56, in 4 runs | theauditflow `docs/reference/eval-2026-12-29-masking-roundtrip.md:40` |
| Lantri | personen met een naamdeel van ≥ 4 letters als woord in een verzoek | 0 van 15 | idem |
| Lantri | verzoeken geweigerd door de controle | 0 | idem |
| Lantri | span-lek namen, alle drie de labbedrijven | 5 van 1.000 (bovengrens 1,2 %) | theauditflow `docs/reference/eval-2026-12-26-pseudonymisation.md:45` |
| Lantri | span-lek andere types | 0 van 300 per type | idem |
| Wordsworth | box maps na herberekening | 409 vergeleken, 409 dezelfde boxen, 0 nieuw geweigerd | `openspec/changes/archive/2027-01-01-box-map-safety/tasks.md:19-20` |
| Wordsworth | vervangen tekst zichtbaar in de PDF | 0 van 408 | `openspec/changes/archive/2026-12-31-box-every-spelling/design.md:52` |
| Wordsworth | recall per type op de Woo-gold (mag niet dalen; fp per type gerapporteerd) | tabel meting 09 | `docs/explanation/meting-pii-woo-09.md` |

Een gedragswijziging die een van deze cijfers slechter maakt, gaat niet door
zonder Marks woord.

### Migratieplan

Kosten grof: S ≈ 0,5 tot 1 M tokens, M ≈ 2 tot 4 M, L ≈ 6 tot 10 M
(inclusief metingen). Alles samen orde 20 tot 35 M tokens, gespreid over een
paar weken, binnen de 20 %-grens per project.

| # | Stap | Maat | Gedrag verandert? | Bewijs |
|---|---|---|---|---|
| 1 | Repo `nl-pii-core` aanmaken: privé, MIT, `uv`, Python 3.12, Engels, bestanden ≤ 200 regels, CI met pytest. Leeg pakket. | S | nee | CI groen |
| 2 | **Testset eerst.** Gevallen uit beide testsuites en §1 overzetten; beide producten draaien hem tegen hun huidige code, met `divergences.yml`. | M | nee | beide groen; de divergences zijn precies de drift van vandaag |
| 3 | Validatie en patronen naar het pakket: de unie (Lantri's patterns-2 plus de BSN met streepjes, opnieuw geschreven). Lantri stapt als eerste over; `patterns-3`. | M | Lantri: alleen BSN met streepjes | LAN tests; span-lek-eval opnieuw (≤ 5 van 1.000, 0 van 300); offline round trip |
| 4 | Normalisatie en spellingen naar het pakket (WW `normalization.py` + de spellingen uit `locate_patterns.py`). Wordsworth stapt over zonder gedragswijziging (`n1` blijft). Lantri normaliseert daarna BSN en postcode per type: één waarde, één placeholder. | M | WW nee; LAN ja | WW: box-map dry run 409 van 409 gelijk; LAN: round trip 0 van 56 |
| 5 | Wordsworth neemt de bredere patronen over (BSN met punten en spaties, IBAN in groepen, telefoon, initialen, postcode met huisnummer). **Verandert een belofte**: eigen OpenSpec-change, meting 09 voor en na, over-detectie 07/08, herverwerking van het corpus, box-map dry run, Marks woord voor productie. | L | ja | meting 09: geen type lager in recall; 0 nieuw geweigerde box maps |
| 6 | Lijsten als data naar het pakket: tussenvoegsels (unie, 18 plus `van der`/`van den`), voornamen, rolwoorden NL/EN (Lantri's never-defaults en WW's allow-PERSON samen, elk met reden), publieke namen. Elk product kiest welke lijsten het toepast en legt hun hash vast. | M | per product, elk met eigen meting | testset; productcijfers |
| 7 | Eén client voor OpenAnonymiser in het pakket (uit Lantri's `detector.py`: `/analyze`, overlap, witruimte-correctie, spancontrole, één retry, fail-closed). Wordsworth stapt over van de vervangen tekst van `/anonymize` op spans. | M | WW: plaats van vervanging kan verschuiven | meting 09 voor en na; WW chunking-tests |
| 8 | Homelab: beide instanties op één digest via een gedeeld kustomize-component; een Job die het modeldeel van de testset draait. | S | nee | beide pods op hetzelfde digest; Job-rapport |
| 9 | Afspraak vastleggen in beide contracten (`CLAUDE.md` / `AGENTS.md`): een verbetering aan herkenning gaat naar `nl-pii-core`, niet lokaal; roadmap-items in beide. | S | nee | PR's |

Elke stap is los terug te draaien: het product zet de vorige pin terug en
bouwt opnieuw. Stap 5 heeft daarbij de herverwerking, waarvan de change zelf
moet laten zien dat het oude image de nieuwe tokens nog kan tonen.

## 5. Open vragen voor Mark

1. **Optie (c)?** Default: ja; stappen 1 en 2 starten (geen gedragswijziging
   in een product).
2. **Licentie.** `nl-pii-core` onder MIT, en jouw eigen Lantri-code
   (de toevoegingen van patterns-2, de never-defaults-lijst) daarin ook onder
   MIT. Jij bent de enige auteur van beide; Wordsworth kan niets onder EUPL
   opnemen. Default: ja.
3. **Privé-repo met overgenomen code**, niet openbaar en niet als
   geïnstalleerde afhankelijkheid. Default: privé; openbaar alleen op jouw
   "mag openbaar".
4. **OpenAnonymiser ongewijzigd laten**: geen herkenners aanzetten, upstream
   niet volgen, alleen digest-bumps; en de bron van het draaiende image
   vastleggen met een tag op de commit waaruit het gebouwd is. Default: ja.
5. **Taal van de testset**: Nederlands en Engels (Lantri leest veel Engelse
   beleidsstukken). Default: beide.

Vraag 6 komt terug bij stap 5, met de change: mag Wordsworth in het
Woo-corpus meer gaan anonimiseren (telefoon, BSN met punten, initialen), met
herverwerking van het corpus?
