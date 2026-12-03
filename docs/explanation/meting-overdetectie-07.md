---
status: run
last_reviewed: 2026-12-03
---

# Meting 07 — overdetectie-basislijn: vijf gewone woorden

[Meting 05](meting-overdetectie-05.md) legde vast hoe je het effect van een
lijst meet: één detectierun, twee uitkomsten erachter, nooit een vergelijking
over twee runs heen. Deze meting past dat toe op een klacht uit de
coding-sessie van odin: *"Ordinary words get redacted as
ORGANIZATION/LOCATION/DATE_TIME ('statushouders', 'bewoners',
'woningcorporaties', 'juni', 'wereldvluchtelingendag')"*.

Deze meting beslist niets over een allow-regel of een drempel — zie
[`design.md`](../../openspec/changes/archive/2026-10-30-redaction-overdetection/design.md)
van de change. Ze legt de cijfers vast waarop die beslissing straks rust.

## Status: **run**, 2026-12-03

Gedraaid in het cluster, waar OpenAnonymiser bereikbaar is: een eenmalige Job
`ww-meting-09` in namespace `wordsworth`, image
`ghcr.io/mwest2020/wordsworth@sha256:6246200c…` (`sha-d2ea101`, dezelfde
`src/` en `lists/` als `main` op die dag), `WORDSWORTH_OPENANONYMISER_URL` =
`http://openanonymiser.openanonymiser.svc.cluster.local:8080`
(openanonymiser-light v1.3.0, volgens de image-tag van de deployment). Alleen de service gelezen: geen database, geen
secrets, niets geïngest; de Job en zijn ConfigMap zijn na afloop verwijderd.
De health-check gaf `reachable True`.

```bash
python -m wordsworth.eval.overdetection_run tests/fixtures/pii_gold_synthetic.jsonl \
    --lists /app/lists --out /tmp/m07.md
python -m wordsworth.eval.pii_run tests/fixtures/pii_gold_synthetic.jsonl --json
python -m wordsworth.eval.pii_run tests/fixtures/pii_gold_synthetic.jsonl --lists /app/lists --json
```

> what detection would do now on this text

## Uitkomst: per type, zonder en met lijsten

Corpus: `tests/fixtures/pii_gold_synthetic.jsonl`, **10 synthetische zinnen,
20 gouden spans**. Lagen `deterministic,openanonymiser`. Span-niveau (exacte
start, eind en type).

| type | gold | precisie zonder | recall zonder | fp zonder | precisie met | recall met | fp met |
| --- | --- | --- | --- | --- | --- | --- | --- |
| BSN | 2 | 0.500 | 1.000 | 2 | 0.500 | 1.000 | 2 |
| EMAIL | 2 | 1.000 | 1.000 | 0 | 1.000 | 1.000 | 0 |
| IBAN | 2 | 1.000 | 1.000 | 0 | 1.000 | 1.000 | 0 |
| LOCATION | 5 | 0.714 | 1.000 | 2 | 0.714 | 1.000 | 2 |
| ORGANIZATION | 0 | 0.000 | 0.000 | 1 | 0.000 | 0.000 | 1 |
| PERSON | 8 | 0.600 | 0.750 | 4 | 0.667 | 0.750 | 3 |
| PHONE_NUMBER | 1 | 1.000 | 1.000 | 0 | 1.000 | 1.000 | 0 |
| **alles** | 20 | 0.667 | 0.900 | 9 | 0.692 | 0.900 | 8 |

lekken zonder lijsten: 0
lekken met lijsten: 0

Op tokenniveau is de recall 1.000: de twee gemiste PERSON-spans zijn
grensverschillen (een deel van de naam gevonden), geen gemiste namen. De
lijsten halen één PERSON-vals-positief weg en kosten geen recall.

## Per laag (zonder lijsten, elke laag los gescoord)

| laag | type | precisie | recall | tp | fp | fn |
| --- | --- | --- | --- | --- | --- | --- |
| deterministic | BSN, EMAIL, IBAN | 1.000 | 1.000 | 6 | 0 | 0 |
| deterministic | alles | 1.000 | 0.300 | 6 | 0 | 14 |
| openanonymiser | BSN | 0.333 | 0.500 | 1 | 2 | 1 |
| openanonymiser | EMAIL | 1.000 | 1.000 | 2 | 0 | 0 |
| openanonymiser | IBAN | — | 0.000 | 0 | 0 | 2 |
| openanonymiser | LOCATION | 0.714 | 1.000 | 5 | 2 | 0 |
| openanonymiser | ORGANIZATION | 0.000 | — | 0 | 1 | 0 |
| openanonymiser | PERSON | 0.600 | 0.750 | 6 | 4 | 2 |
| openanonymiser | PHONE_NUMBER | 1.000 | 1.000 | 1 | 0 | 0 |
| openanonymiser | alles | 0.625 | 0.750 | 15 | 9 | 5 |

De twee BSN-vals-positieven komen van de service, niet van de
deterministische laag (die valideert met de elfproef). Welke waarden dat
waren staat bewust nergens: het rapport telt alleen.

## Hoe de vijf woorden vandaag getypeerd worden

Zonder lijsten, elk in een eigen synthetische zin:

| woord | telling per type |
| --- | --- |
| statushouders | geen detectie |
| bewoners | PERSON=1 |
| woningcorporaties | ORGANIZATION=1 |
| juni | DATE_TIME=1 |
| wereldvluchtelingendag | geen detectie |

Twee van de vijf klachten zijn vandaag niet te reproduceren in een losse zin
(`statushouders`, `wereldvluchtelingendag`). `bewoners` wordt PERSON, en
daarvoor bestaat al een allow-regel onder PERSON. `woningcorporaties`
(ORGANIZATION) en `juni` (DATE_TIME) hebben geen regel.

## Wat dit wel en niet zegt

- **Tien zinnen.** Elk getal hierboven rust op een handvol spans; één span
  verschuift een precisie met tientallen procenten. Dit is een rookproef van de
  meetketen tegen de echte service, geen kwaliteitsuitspraak. Die staat in
  [meting 09](meting-pii-woo-09.md), op 29 echte gepubliceerde documenten.
- **De vijf woorden staan in eigen zinnen**, niet in de documenten waar de
  klacht vandaan kwam. Context verandert wat GLiNER doet; "geen detectie" hier
  is geen bewijs dat het woord in een echt document blijft staan.
- ORGANIZATION en DATE_TIME hebben in dit corpus geen gouden
  spans, dus de absolute precisie van die typen zegt weinig.
