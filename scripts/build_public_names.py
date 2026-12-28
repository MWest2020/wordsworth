# SPDX-License-Identifier: MIT
"""Build `lists/public-names.json`: the gazetteer of public names
(change public-names-are-not-pii).

Mark, 2026-12-28: "namen provincies, steden en overheden zijn nooit PII, het
zijn geen personen." This script turns open datasets into the list the
de-identification step reads, and records where every part came from:

- **Places**: CBS StatLine table 86312NED, *Woonplaatsen in Nederland 2026*
  (CC BY 4.0): every woonplaats with its gemeente and provincie. Gives the
  2,502 woonplaatsen, 342 gemeenten and 12 provincies.
- **Government bodies**: the Register van Overheidsorganisaties export
  (`organisaties.overheid.nl/archive/exportOO.xml`, CC0): name and
  abbreviation of every body of a government type (see `BODY_TYPES`). Only the
  organisation's own name and abbreviation are read -- never the `functies`
  block, which names people.
- **Countries**: Wikidata, every current sovereign state (Q3624078) with its
  Dutch label (CC0).
- **Supplement**: a short hand-written list in this file (`SUPPLEMENT`), each
  entry with its reason, for names the datasets spell differently from how
  documents do (`Den Haag`, `Friesland`, `Nederland`) and for constitutional
  bodies that are no row in the register (`Gedeputeerde Staten`).

    uv run python scripts/build_public_names.py DOWNLOAD_DIR [--fetch]

`--fetch` downloads the three sources into DOWNLOAD_DIR first; without it the
files already there are used. The sha256 of every source file goes into the
output, so a reviewer can check that the list came from these bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

UA = "wordsworth-gazetteer/0.1 (+https://github.com/MWest2020/wordsworth)"
OUT = Path(__file__).resolve().parent.parent / "lists" / "public-names.json"

CBS_TABLE = "86312NED"
CBS_BASE = f"https://opendata.cbs.nl/ODataApi/odata/{CBS_TABLE}"
ROO_URL = "https://organisaties.overheid.nl/archive/exportOO.xml"
ROO_NS = "{https://organisaties.overheid.nl/static/schema/oo/export/2.6.13}"
WIKIDATA_QUERY = (
    'SELECT ?c ?nl WHERE { ?c wdt:P31 wd:Q3624078 . FILTER NOT EXISTS '
    '{ ?c wdt:P576 ?end } ?c rdfs:label ?nl FILTER(lang(?nl)="nl") }')
SOURCES = {
    "cbs_woonplaatsen": (f"{CBS_BASE}/TypedDataSet?$format=json",
                         "cbs-86312NED-TypedDataSet.json"),
    "cbs_woonplaatsnamen": (f"{CBS_BASE}/Woonplaatsen?$format=json",
                            "cbs-86312NED-Woonplaatsen.json"),
    "roo": (ROO_URL, "roo-exportOO.xml"),
    "wikidata_landen": (
        "https://query.wikidata.org/sparql?"
        + urllib.parse.urlencode({"query": WIKIDATA_QUERY}),
        "wikidata-sovereign-states-nl.json"),
}

# Register types that are government bodies. Left out on purpose:
# "Organisatie met overheidsbemoeienis" (1,307 rows, among them B.V.s and other
# private-law companies: a company can be someone's eenmanszaak),
# "Overheidsstichting of -vereniging" (private-law foundations),
# "Organisatieonderdeel" and "Landelijk dekkende samenwerkingen" (generic
# plurals such as "Veiligheidsregio's").
BODY_TYPES = {
    "Ministerie", "Zelfstandig bestuursorgaan", "Agentschap", "Inspectie",
    "Adviescollege", "Externe commissie", "Interdepartementale commissie",
    "Rechtspraak", "Hoog College van Staat", "Kabinet van de Koning",
    "Provincie", "Gemeente", "Waterschap", "Regionaal samenwerkingsorgaan",
    "Grensoverschrijdend regionaal samenwerkingsorgaan", "Provinciale Rekenkamer",
    "Koepelorganisatie", "Politie", "Brandweer", "Caribisch openbaar lichaam",
    "Openbaar lichaam voor beroep en bedrijf",
}
# Abbreviations only of these types, and only of three characters or more: a
# two-letter code ("GR", "AR", "DR") is a token of a hundred other things.
ABBREVIATION_TYPES = BODY_TYPES - {"Gemeente", "Provincie", "Waterschap"}

SUPPLEMENT = [
    ("place", "Den Haag", "CBS spelt it 's-Gravenhage; documents write Den Haag."),
    ("place", "Den Bosch", "CBS spelt it 's-Hertogenbosch; documents write Den Bosch."),
    ("place", "Friesland", "The province; CBS spells it Fryslân."),
    ("place", "Nederland", "The country; Wikidata's label is Koninkrijk der Nederlanden."),
    ("place", "Denemarken", "Wikidata's label is Koninkrijk Denemarken."),
    ("place", "China", "Wikidata's label is Volksrepubliek China."),
    ("place", "Eswatini", "Current name; Wikidata's Dutch label is Swaziland."),
    ("place", "Congo", "Short form used for both Congo states."),
    ("place", "Amerika", "Common Dutch name for the United States."),
    ("place", "Europa", "The continent."),
    ("place", "Caribisch Nederland", "Bonaire, Sint Eustatius and Saba together."),
    ("place", "Aruba", "Country within the Kingdom."),
    ("place", "Curaçao", "Country within the Kingdom."),
    ("place", "Sint Maarten", "Country within the Kingdom."),
    ("place", "Bonaire", "Special municipality; the register lists 'Openbaar Lichaam Bonaire'."),
    ("place", "Randstad", "Region of the western Netherlands, no person."),
    ("body", "Rijksoverheid", "The central government."),
    ("body", "Rijk", "The central government ('het Rijk')."),
    ("body", "Staat der Nederlanden", "The State as a legal person."),
    ("body", "Staten-Generaal", "Parliament."),
    ("body", "Tweede Kamer", "Parliament; the register lists 'Tweede Kamer der Staten-Generaal'."),
    ("body", "Eerste Kamer", "Parliament; the register lists 'Eerste Kamer der Staten-Generaal'."),
    ("body", "kabinet", "The government."),
    ("body", "Provinciale Staten", "Provincial council, a body of every province."),
    ("body", "Gedeputeerde Staten", "Provincial executive, a body of every province."),
    ("body", "GS", "Gedeputeerde Staten, the abbreviation every province uses."),
    ("body", "college van burgemeester en wethouders", "Municipal executive."),
    ("body", "college van B&W", "Municipal executive."),
    ("body", "college van B en W", "Municipal executive."),
    ("body", "Raad van State", "Council of State; in the register under its divisions."),
    ("body", "Europese Unie", "Public body of which the Netherlands is a member."),
    ("body", "EU", "Europese Unie."),
    ("body", "Europese Commissie", "Executive of the European Union."),
    ("body", "Europees Parlement", "Parliament of the European Union."),
    ("body", "Verenigde Naties", "Intergovernmental organisation."),
]


def fetch(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for url, name in SOURCES.values():
        accept = ("application/sparql-results+json" if "wikidata" in url
                  else "*/*")
        req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                   "Accept": accept})
        with urllib.request.urlopen(req, timeout=300) as r:
            (directory / name).write_bytes(r.read())


def _clean(name: str | None) -> str:
    return " ".join((name or "").split())


def places(directory: Path) -> tuple[set[str], set[str], set[str]]:
    rows = json.loads((directory / SOURCES["cbs_woonplaatsen"][1]).read_bytes())["value"]
    names = {d["Key"]: _clean(d["Title"]) for d in json.loads(
        (directory / SOURCES["cbs_woonplaatsnamen"][1]).read_bytes())["value"]}
    woonplaatsen = {names[r["Woonplaatsen"]] for r in rows}
    gemeenten = {_clean(r["Naam_2"]) for r in rows}
    provincies = {_clean(r["Naam_4"]) for r in rows}
    return woonplaatsen, gemeenten, provincies


def bodies(directory: Path) -> set[str]:
    root = ET.parse(directory / SOURCES["roo"][1]).getroot()
    out: set[str] = set()
    for org in root.find(ROO_NS + "organisaties").findall(ROO_NS + "organisatie"):
        types = {t.text for t in org.findall(f"{ROO_NS}types/{ROO_NS}type")}
        if not types & BODY_TYPES:
            continue
        name = _clean(org.findtext(ROO_NS + "naam"))
        if not name:
            continue
        out.add(name)
        if "Ministerie" in types and not name.lower().startswith("ministerie"):
            out.add(f"Ministerie van {name}")   # the register lists "Algemene Zaken"
        abbreviation = _clean(org.findtext(ROO_NS + "afkorting"))
        if (types & ABBREVIATION_TYPES and len(abbreviation) >= 3
                and abbreviation != name):
            out.add(abbreviation)
    return out


def countries(directory: Path) -> set[str]:
    data = json.loads((directory / SOURCES["wikidata_landen"][1]).read_bytes())
    return {_clean(b["nl"]["value"]) for b in data["results"]["bindings"]}


def build(directory: Path) -> dict:
    woonplaatsen, gemeenten, provincies = places(directory)
    landen = countries(directory)
    organen = bodies(directory)
    for kind, name, _ in SUPPLEMENT:
        (organen if kind == "body" else landen).add(name)
    provenance = []
    for key, (url, name) in SOURCES.items():
        raw = (directory / name).read_bytes()
        provenance.append({"source": key, "url": url, "file": name,
                           "sha256": hashlib.sha256(raw).hexdigest(),
                           "bytes": len(raw)})
    return {
        "_over_dit_bestand": [
            "Public names: places and government bodies. Mark, 2026-12-28:",
            "'namen provincies, steden en overheden zijn nooit PII, het zijn",
            "geen personen.' A LOCATION or ORGANIZATION detection whose whole",
            "value is one of these names is not pseudonymised. Person names,",
            "addresses and every other type are untouched (change",
            "public-names-are-not-pii, src/wordsworth/public_names.py).",
            "Generated by scripts/build_public_names.py; do not edit by hand,",
            "add to SUPPLEMENT there (with a reason) and rebuild.",
        ],
        "_herkomst": {
            "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "licences": {"cbs": "CC BY 4.0 (Centraal Bureau voor de Statistiek)",
                         "roo": "CC0 (Register van Overheidsorganisaties)",
                         "wikidata": "CC0"},
            "sources": provenance,
            "supplement": [{"kind": k, "name": n, "reden": r} for k, n, r in SUPPLEMENT],
            "counts": {"woonplaatsen": len(woonplaatsen), "gemeenten": len(gemeenten),
                       "provincies": len(provincies), "landen": len(landen),
                       "organen": len(organen)},
        },
        "provincies": sorted(provincies),
        "gemeenten": sorted(gemeenten),
        "woonplaatsen": sorted(woonplaatsen),
        "landen": sorted(landen),
        "organen": sorted(organen),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("download_dir", type=Path)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        fetch(args.download_dir)
    data = build(args.download_dir)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
    print(json.dumps(data["_herkomst"]["counts"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
