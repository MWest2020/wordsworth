---
status: run
last_reviewed: 2026-12-03
---

# Meting 08 — de particle-regel als laag in de overdetectie-basislijn

Vervolg op [meting 07](meting-overdetectie-07.md): dezelfde basislijn, nu met
`dutch_particle_name` als derde laag naast `deterministic` en
`openanonymiser`. De change `particle-names-measured` bestaat omdat
`eval/pii_run.py` en `eval/overdetection_run.py` de particle-regel
(`particle-names-rule`) voorheen niet konden zien: zonder een laag ervoor was
"voor en na" door constructie identiek.

De basislijn draait tegen OpenAnonymiser (`WORDSWORTH_OPENANONYMISER_URL`);
zie [meting 07](meting-overdetectie-07.md) voor waarom de deterministische
laag — en nu ook de particle-laag — dit niet kunnen vervangen: geen van beide
heeft een ORGANIZATION/LOCATION/DATE_TIME-detector.

Zelf draaien:

```bash
python -m wordsworth.eval.overdetection_run gold.jsonl --lists lists \
    --layers deterministic,openanonymiser,dutch_particle_name \
    --out docs/explanation/meting-overdetectie-08.md
```

## Status: **run**, 2026-12-03

Op 2026-11-06 kon dit niet draaien: in de build-omgeving was de service niet
bereikbaar (`httpx.ConnectError: Connection refused`), en dit bestand zei
daarom "not run". Op 2026-12-03 gedraaid in het cluster, in dezelfde
eenmalige Job als [meting 07](meting-overdetectie-07.md) (image `sha-d2ea101`,
OpenAnonymiser v1.3.0 (image-tag van de deployment) via `WORDSWORTH_OPENANONYMISER_URL`, health-check
`reachable True`, alleen-lezen, Job daarna verwijderd).

## Wat deze derde laag toevoegt

`dutch_particle_name` matcht alleen `<voornaam uit de gazetteer> <partikel>
<achternaam>`. Op de vijf woorden van meting 07 (`statushouders`, `bewoners`,
`woningcorporaties`, `juni`, `wereldvluchtelingendag`) verandert hij niets,
want geen van die woorden heeft die vorm. Het enige effect op déze basislijn
is een eventuele extra PERSON-detectie op een naam die al als partikelnaam in
het fixture-corpus voorkomt (`Janine van Dijk`,
`tests/fixtures/pii_gold_synthetic.jsonl`). (Tot 2026-12-03 stond hier dat die
naam een allow-regel onder PERSON heeft; die regel bestaat niet, en de run
bevestigt dat: de recall met lijsten blijft 0.750.)

## Los daarvan: wat deze laag op de PII-evaluatie doet

Op een los gebouwde set van tien namen waarvan de voornaam niet in de
gazetteer zit (`docs/reference/evaluation.md`, sectie "The `dutch_particle_name`
layer"), scoort `dutch_particle_name` alleen 0 van 10: de regel is verankerd
op de gazetteer en kan een voornaam die er niet in staat per definitie niet
vinden. Dat getal staat in dat andere document, niet hier — deze pagina blijft
bij de overdetectie-basislijn.

## Twee dingen die deze meting niet beweert

Elk een losse, volledig Engelse zin, de vaste bewoording uit de change:

Recall on real documents is unknown.

The Gooise Meren miss is not closed by this change.

In het Nederlands: deze meting zegt niets over de recall op echte, nog niet
eerder geanonimiseerde documenten, en document `1c87f856` uit het pilotrapport
(wordsworth #284) houdt zijn leesbare naam totdat
`reanonymise-particle-name-documents` het herverwerkt.


## Uitkomst: per type, zonder en met lijsten

Corpus: `tests/fixtures/pii_gold_synthetic.jsonl`, **10 synthetische zinnen,
20 gouden spans**. Lagen `deterministic,openanonymiser,dutch_particle_name`.

> what detection would do now on this text

| type | gold | precisie zonder | recall zonder | fp zonder | precisie met | recall met | fp met |
| --- | --- | --- | --- | --- | --- | --- | --- |
| BSN | 2 | 0.500 | 1.000 | 2 | 0.500 | 1.000 | 2 |
| EMAIL | 2 | 1.000 | 1.000 | 0 | 1.000 | 1.000 | 0 |
| IBAN | 2 | 1.000 | 1.000 | 0 | 1.000 | 1.000 | 0 |
| LOCATION | 5 | 0.714 | 1.000 | 2 | 0.714 | 1.000 | 2 |
| ORGANIZATION | 0 | 0.000 | 0.000 | 1 | 0.000 | 0.000 | 1 |
| PERSON | 8 | 0.600 | 0.750 | 4 | 0.667 | 0.750 | 3 |
| PHONE_NUMBER | 1 | 1.000 | 1.000 | 0 | 1.000 | 1.000 | 0 |

lekken zonder lijsten: 0
lekken met lijsten: 0

**Identiek aan meting 07, tot op de laatste telling.** De derde laag verandert
op dit corpus niets.

## Per laag (zonder lijsten, elke laag los gescoord)

| laag | type | precisie | recall | tp | fp | fn | lekken (laag alleen) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| deterministic | alles | 1.000 | 0.300 | 6 | 0 | 14 | 14 |
| openanonymiser | alles | 0.625 | 0.750 | 15 | 9 | 5 | 2 |
| dutch_particle_name | PERSON | 1.000 | 0.125 | 1 | 0 | 7 | |
| dutch_particle_name | alles | 1.000 | 0.050 | 1 | 0 | 19 | 19 |

De particle-laag vindt precies één naam (`Janine van Dijk`, de enige
partikelnaam met een gazetteer-voornaam in het fixture-corpus), en die vindt
OpenAnonymiser al met exact dezelfde grenzen. Daarom is de gecombineerde tabel
gelijk aan die van meting 07: de laag voegt hier geen span toe en neemt er geen
weg. Wat hij op echte documenten doet staat in
[meting 09](meting-pii-woo-09.md).

## Hoe de vijf woorden vandaag getypeerd worden

| woord | telling per type |
| --- | --- |
| statushouders | geen detectie |
| bewoners | PERSON=1 |
| woningcorporaties | ORGANIZATION=1 |
| juni | DATE_TIME=1 |
| wereldvluchtelingendag | geen detectie |

Gelijk aan meting 07, zoals voorspeld: geen van de vijf woorden heeft de vorm
`<voornaam> <partikel> <achternaam>`.

## Datum

2026-12-03, in het cluster. Tien zinnen: een rookproef van de meetketen, geen
kwaliteitsuitspraak.
