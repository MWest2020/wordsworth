---
status: run
last_reviewed: 2026-12-07
---

# Meting 09 — PII-detectie op 29 gepubliceerde Woo-documenten, met gold

De eerste meting van precisie en recall op **echte** documenten in plaats van
zinnen die we zelf schreven. Tot nu toe kon dat niet: een echt corpus heeft
geen offsets ([meting 01](meting-woo-corpus-01.md), "Wat deze meting NIET
zegt"), en [meting 07](meting-overdetectie-07.md) en
[08](meting-overdetectie-08.md) draaien op tien synthetische zinnen.

## Status: **run**, 2026-12-03

Dezelfde eenmalige cluster-Job als 07 en 08 (`ww-meting-09`, namespace
`wordsworth`, image `sha-d2ea101` = `src/` en `lists/` van `main`,
OpenAnonymiser v1.3.0 (image-tag van de deployment) via `WORDSWORTH_OPENANONYMISER_URL`, health-check
`reachable True`). Alleen de service gelezen; geen database, geen secrets,
geen productie-workload aangeraakt; Job en ConfigMap daarna verwijderd.

```bash
python -m wordsworth.eval.overdetection_run woo.jsonl --lists /app/lists \
    --layers deterministic,openanonymiser,dutch_particle_name
python -m wordsworth.eval.pii_run woo.jsonl --layers deterministic,openanonymiser,dutch_particle_name --json
python -m wordsworth.eval.pii_run woo.jsonl --layers ... --lists /app/lists --json
```

`woo.jsonl` is herbouwd met `scripts/eval/rebuild_woo_gold.py` uit de
publieke PDF's (zie [`pii-gold-woo.md`](../reference/pii-gold-woo.md)).

> what detection would do now on this text

## Het corpus

- **29 fragmenten** (de eerste ~2.800 tekens) uit **29 PDF's** van **20
  Woo-besluiten** van Provincie Gelderland, 2020–2026: besluitbrieven,
  Woo-verzoeken, e-mails, facturen, een ontheffing, een vergunning. Gekozen per
  jaargang met een vaste seed uit de DiWoo-sitemap van `open.gelderland.nl`;
  scans zonder tekstlaag en stukken onder 500 tekens vielen af. Herkomst per PDF (URL, besluitpagina,
  ophaaltijd, sha256, publieke status) in
  [`meting-pii-woo-09.herkomst.jsonl`](meting-pii-woo-09.herkomst.jsonl).
- **507 gouden spans**: ORGANIZATION 144, DATE_TIME 121, LOCATION 93,
  ADDRESS 39, EMAIL 36, POSTCODE 30, PHONE_NUMBER 27, PERSON 11, IBAN 6, BSN 0.
- **Geen tekst in git**, alleen offsets en hashes
  ([`meting-pii-woo-09.gold.jsonl`](meting-pii-woo-09.gold.jsonl)).
- **Gooise Meren kon niet.** `bestuur.gooisemeren.nl` zit (2026-12-03) nog
  steeds achter een Anubis-proof-of-work, en `gooisemeren.nl` zegt in
  robots.txt `Disallow: /*.pdf$`. `open.overheid.nl` en `repository.overheid.nl`
  zeggen `Disallow: /`. `woo.arnhem.nl` is een ArcGIS-app zonder HTML-links.
  `open.gelderland.nl` zegt `Allow: /`; daar komt alles vandaan.

**Tweede annotator.** Een onafhankelijke subagent annoteerde 8 willekeurig
gekozen documenten (seed 9: w01 w05 w06 w09 w12 w15 w20 w22, 135 spans) met
dezelfde richtlijnen, zonder de eerste annotatie te zien. Overeenstemming
**vóór** arbitrage: exact (zelfde start, eind en type) **F1 0,948** (128 van 135);
op overlap met hetzelfde type **0,989** (tweezijdig). Alle zeven verschillen waren grenzen
of randgevallen (`De Veluwe` of `Veluwe`, een weekdag voor de datum, één
datumbereik of twee, `Facebook` als organisatie, een afgekapte bedrijfsnaam),
geen enkel verschil over de vraag of er een persoonsgegeven stond. Twee
gevallen zijn na arbitrage aangepast, drie regels zijn aan de richtlijnen
toegevoegd.

## Uitkomst zoals de CLI het meet

Span-niveau, lagen samen, zonder lijsten; laatste twee kolommen met lijsten.

| type | gold | P | R | tp | fp | fn | token R | R met lijsten | fp met lijsten |
|---|---|---|---|---|---|---|---|---|---|
| ADDRESS | 39 | 0.00 | 0.00 | 0 | 0 | 39 | 0.00 | 0.00 | 0 |
| DATE_TIME | 121 | 0.60 | 0.63 | 76 | 50 | 45 | 0.90 | 0.63 | 50 |
| EMAIL | 36 | 0.50 | 1.00 | 36 | 36 | 0 | 1.00 | 1.00 | 36 |
| IBAN | 6 | 0.67 | 0.33 | 2 | 1 | 4 | 0.70 | 0.33 | 1 |
| LOCATION | 93 | 0.17 | 0.35 | 33 | 156 | 60 | 0.48 | 0.35 | 166 |
| ORGANIZATION | 144 | 0.23 | 0.53 | 77 | 262 | 67 | 0.69 | 0.53 | 259 |
| PERSON | 11 | 0.03 | 1.00 | 11 | 374 | 0 | 1.00 | 1.00 | 192 |
| PHONE_NUMBER | 27 | 0.28 | 0.37 | 10 | 26 | 17 | 0.70 | 0.37 | 26 |
| POSTCODE | 30 | 1.00 | 0.53 | 16 | 0 | 14 | 0.51 | 0.53 | 0 |
| URL | 0 | — | — | 0 | 0 | 0 | — | — | 6 |
| **alles** | 507 | 0.22 | 0.51 | 261 | 905 | 246 | 0.69 | 0.51 | 736 |

Lekken (gouden span zonder enige overlappende detectie): **90 zonder
lijsten, 76 met**.

## Eerst een meetfout in de service, niet in de detectie

OpenAnonymiser geeft offsets ten opzichte van de tekst **zonder de
witruimte vooraan**. In alle 7 fragmenten die met witruimte beginnen (3 of 6
tekens, zoals ` \r\n`) valt geen enkele span van de service op zijn plek, en de
beste verschuiving is precies die lengte (w09: 0 exact bij verschuiving 0, 8
bij 3). In de andere 22 kloppen de offsets exact. Issue
[#605](https://github.com/MWest2020/wordsworth/issues/605).

In de pijplijn lekt dit niet: `_pseudonymize_entities` vervangt op de waarde,
niet op de offset, en de lijsten toetsen ook op de waarde. Maar beide
eval-CLI's scoren op offsets en tellen zo goede detecties als fout. Daarom
staat hieronder ook de **gecorrigeerde** tabel: dezelfde detecties (een tweede
run die de spans zonder tekst uitschreef; zijn ongecorrigeerde telling is
gelijk aan de tabel hierboven, tot op elke tp/fp/fn), met de spans van
OpenAnonymiser verschoven met de witruimte vooraan.

| type | P | R | tp | fp | fn | token R | fp met lijsten |
|---|---|---|---|---|---|---|---|
| DATE_TIME | 0.79 | **0.83** | 100 | 26 | 21 | 0.99 | 26 |
| EMAIL | 0.58 | 1.00 | 36 | 26 | 0 | 1.00 | 26 |
| LOCATION | 0.20 | 0.40 | 37 | 152 | 56 | 0.52 | 160 |
| ORGANIZATION | 0.27 | 0.64 | 92 | 247 | 52 | 0.75 | 244 |
| PERSON | 0.03 | 1.00 | 11 | 374 | 0 | 1.00 | 192 |
| PHONE_NUMBER | 0.56 | **0.74** | 20 | 16 | 7 | 0.84 | 16 |
| **alles** | 0.27 | 0.62 | 314 | 842 | 193 | 0.75 | 671 |

ADDRESS, IBAN en POSTCODE veranderen niet. Lekken: 89 zonder, 75 met lijsten.

## Per laag (gecorrigeerd, zonder lijsten, elke laag los)

| laag | P | R | tp | fp | fn | lekken |
|---|---|---|---|---|---|---|
| deterministic | 0.98 | 0.10 | 50 | 1 | 457 | 456 |
| openanonymiser | 0.26 | 0.58 | 294 | 841 | 213 | 101 |
| dutch_particle_name | 1.00 | 0.002 | 1 | 0 | 506 | 506 |

- **deterministic**: EMAIL P 0,97 R 0,92; POSTCODE P 1,00 R 0,53; IBAN 1 van 6.
  Alle 14 gemiste postcodes staan achter `Postbus`: dat is de bedoelde
  uitzondering. Postcodes die géén postbus zijn: **15 van 15**. De zestiende
  vondst staat achter een door OCR verminkte postbusregel (`Postbus gogo`):
  daar herkent de uitzondering de postbus niet meer, en wordt een
  postbus-postcode toch vervangen. De drie
  gemiste e-mailadressen zijn door OCR met een spatie gebroken. Gemiste IBANs:
  vier keer OCR (`O` voor `0`, `o` in `BNGHo`), en één keer **een IBAN met
  spaties** (`NL.. ABNA 0480 ....`), de gewone drukvorm. Die laatste mist de
  regex door zijn vorm, niet door ruis.
- **openanonymiser**: alle 11 personen gevonden; DATE_TIME 0,83; ORGANIZATION
  0,64; LOCATION 0,40; PHONE_NUMBER 0,74. Geen enkele ADDRESS- of
  POSTCODE-span: de service levert die typen niet.
- **dutch_particle_name**: één vondst (`Janine van der Zijl`, een ambtenaar die
  ondertekent), exact goed, en die vond OpenAnonymiser ook al.

## Waar de overdetectie zit

Met lijsten, gecorrigeerd, waarden van minstens 3 tekens (kortere slaat de
pseudonymizer over), zonder overlap met enige gouden span:

- **PERSON, 117**: functiewoorden, geen namen: `ambtenaren` (11), `personen`
  (8), `uw cliënte` (6), `persoon` (6), `uw verzoek` (5), `natuurlijke
  personen` (5), `bestuurders`, `burgemeester`, `wethouder`,
  `vragensteller`. Vooral de vaste privacyalinea van elke besluitbrief.
- **ORGANIZATION, 202**: `wij` (45), `Provincieloket` (18), `provincie` (10),
  `Woo` (10), `provinciale systemen` (8), `Wet open overheid (Woo)` (11 in
  varianten over regelafbrekingen), `college van burgemeester en wethouders`
  (die laatste is een gold-fout, zie hieronder).
- **LOCATION, 71**: soortnamen voor plekken: `bouwwerk`, `festivalterrein`,
  `evenemententerrein`, `kantoor`, `magazijn`, `projectgebied`.

De lijsten halen 182 PERSON-vals-positieven weg (374 → 192) en kosten geen
recall. De deny-lijst voegt 17 LOCATION- en 6 URL-detecties toe; daardoor
stijgen de LOCATION-vals-positieven (152 → 160) en dalen de lekken (89 → 75).
Webadressen zijn bewust geen gold (zie de richtlijnen).

## Wat er overblijft aan lekken van het type persoonsgegeven

Na lijsten en correctie: **PERSON 0, EMAIL 0**. Wel: PHONE_NUMBER 6 (het
provincienummer, vier keer; het gemeentenummer `14024`; het algemene nummer
van gemeente Nijmegen), IBAN 3 (de rekening van de provincie, door OCR
verminkt), ADDRESS 18 (13 postbussen, 3 keer `Markt 11` van het provinciehuis,
en twee adressen van geadresseerden: een onderzoeksbureau en een krant) en
POSTCODE 14 (allemaal postbussen). Of dat onderzoeksbureau een eenmanszaak is,
is vanaf hier niet na te gaan; is het dat, dan is zijn straat en huisnummer
wél een persoonsgegeven, net als het mobiele nummer en het e-mailadres van de
eenmanszaak in w08. Die laatste twee zijn gevonden.

## Wat dit wel en niet zegt

- **Recall op wat de uitgever liet staan, niet op wat hij weglakte.** Wat een
  privépersoon identificeerde is in deze documenten al vervangen door
  `5.1.2e`. De 11 personen zijn ambtenaren en bestuurders die in functie
  tekenen of mailen. Recall op ongeredigeerde stukken blijft onbekend.
- **Klein.** 11 personen, 6 IBANs, 0 BSN's. Een PERSON-recall van 1,00 op 11
  is iets anders dan op 1.100; het betrouwbaarheidsinterval is ruim
  (Wilson 95%: 0,74–1,00).
- **Eén uitgever, één sjabloon.** 16 van de 29 fragmenten zijn Woo-besluitbrieven
  met dezelfde vaste alinea's en hetzelfde briefhoofd. De overdetectie in die
  alinea's telt dus vele keren mee; per document is het beeld minder somber dan
  de totalen.
- **Gold is aanwezigheid, geen redactiebeleid.** ORGANIZATION, LOCATION en
  DATE_TIME staan in de gold omdat ze in de tekst staan, niet omdat ze weg
  moeten. Lees de lage precisie daar als "wat de service extra raakt", en de
  lage recall als "wat hij niet als dat type ziet".
- **Span-niveau is streng.** De token-recall (0,75 overall, gecorrigeerd)
  laat zien hoeveel er half geraakt wordt: `Markt 11 6811 CG Arnhem` als één
  LOCATION telt nul exacte treffers.

## Bekende fouten in de gold (review, na de run)

De onafhankelijke review las 18 van de 29 documenten (381 spans) volledig na
en vond geen fout in PERSON, EMAIL, PHONE_NUMBER, IBAN, POSTCODE of DATE_TIME.
Wel, en de gold blijft bewust zoals hij gedraaid is, zodat elk getal hierboven
naar dit bestand terug te leiden is:

- w03: een straat met huisnummer over een regelafbreking is niet als ADDRESS
  gelabeld (hetzelfde adres staat verderop wel). Het telt daardoor hierboven
  als een LOCATION-vals-positief in plaats van een treffer.
- w03: `college van burgemeester en wethouders` (2 keer) niet als
  ORGANIZATION gelabeld, terwijl `Gedeputeerde Staten` dat wel is. De
  richtlijn noemt het nu expliciet.
- w18: `Markt 681 CG` is een OCR-samenvoeging van adres en postcode, als één
  ADDRESS gelabeld.
- Twijfel: `Provincie Gelderland` in het veld "Locatie" (w10) als
  ORGANIZATION; `Beun ngen` (OCR voor Beuningen) in een kopregel niet
  gelabeld.

Geschatte foutkans op de gelezen documenten: ADDRESS ~3%, ORGANIZATION ~2%,
de PII-typen 0. De oorzaak van de eerste twee is dezelfde: het labelscript
matcht oppervlaktes, en een naam die over een regelafbreking loopt moet apart
worden opgegeven. Dat staat nu in de richtlijnen.

## Besluiten na deze meting (7 december 2026)

Mark kreeg op 3 december vier vragen bij deze cijfers, elk met een standaard.
Op 7 december, de afgesproken startdag, was er geen ander antwoord, dus de
standaarden gelden:

1. **De offsetverschuiving (#605) wordt alleen aan de evaluatiekant
   opgevangen.** De driver blijft zoals hij is; metingen melden beide getallen
   (gemeten en gecorrigeerd), zoals hierboven. Er lekt niets in de pijplijn
   (vervangen op waarde, lijsten op waarde). Wie later offsets gaat gebruiken
   (redactie op span, markeren) bouwt eerst de controle `text[start:end] ==
   e.text` uit #605 in.
2. **Geen nieuwe allow-regels.** De overdetectie van functiewoorden en
   soortnamen (`ambtenaren`, `wij`, `bouwwerk`, …) leidt niet tot extra regels in
   `allow.json`; de lijsten blijven zoals ze in deze meting draaiden. Een
   allow-regel is de enige wijziging die stil tot minder pseudonimisering
   leidt ([detection-lists](../how-to/detection-lists.md)).
3. **IBAN blijft ongewijzigd.** De deterministische regex vangt de IBAN met
   spaties en de door OCR verminkte IBANs niet; dat blijft zo.
4. **Geen ongeredigeerde stukken.** We vragen of verzamelen geen ongeredigeerde
   documenten om recall te meten op wat een uitgever weglakte. Die recall
   blijft onbekend (zie "Wat dit wel en niet zegt").
