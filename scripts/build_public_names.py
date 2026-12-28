# SPDX-License-Identifier: MIT
"""Build `lists/public-names.json`: the gazetteer of public names
(change public-names-are-not-pii; Mark, 2026-12-28: "namen provincies, steden en
overheden zijn nooit PII, het zijn geen personen").

Sources, each recorded in the output with URL and sha256:
- CBS StatLine 86312NED, *Woonplaatsen in Nederland 2026* (CC BY 4.0):
  woonplaatsen with their gemeente and provincie.
- Register van Overheidsorganisaties export (CC0): name and abbreviation of
  every body of a government type (`BODY_TYPES`); never the `functies` block,
  which names people.
- Wikidata (CC0): current sovereign states with their Dutch label.
- `public_names_supplement.json`: names spelled otherwise in documents
  (`Den Haag`) and bodies no register row holds, each with a reason.

    uv run python scripts/build_public_names.py DOWNLOAD_DIR [--fetch]
Deterministic: the same source files give the same bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

UA = "wordsworth-gazetteer/0.1 (+https://github.com/MWest2020/wordsworth)"
OUT = Path(__file__).resolve().parent.parent / "lists" / "public-names.json"

CBS_BASE = "https://opendata.cbs.nl/ODataApi/odata/86312NED"
ROO_NS = "{https://organisaties.overheid.nl/static/schema/oo/export/2.6.13}"
WIKIDATA_QUERY = (
    'SELECT ?c ?nl WHERE { ?c wdt:P31 wd:Q3624078 . FILTER NOT EXISTS '
    '{ ?c wdt:P576 ?end } ?c rdfs:label ?nl FILTER(lang(?nl)="nl") }')
SOURCES = {
    "cbs_woonplaatsen": (f"{CBS_BASE}/TypedDataSet?$format=json", "cbs-86312NED-TypedDataSet.json"),
    "cbs_woonplaatsnamen": (f"{CBS_BASE}/Woonplaatsen?$format=json", "cbs-86312NED-Woonplaatsen.json"),
    "roo": ("https://organisaties.overheid.nl/archive/exportOO.xml", "roo-exportOO.xml"),
    "wikidata_landen": ("https://query.wikidata.org/sparql?" + urllib.parse.urlencode(
        {"query": WIKIDATA_QUERY}), "wikidata-sovereign-states-nl.json"),
}

# Government types. Left out: "Organisatie met overheidsbemoeienis" (B.V.s: a
# company can be an eenmanszaak), private-law foundations, units, plurals.
BODY_TYPES = {
    "Ministerie", "Zelfstandig bestuursorgaan", "Agentschap", "Inspectie",
    "Adviescollege", "Externe commissie", "Interdepartementale commissie",
    "Rechtspraak", "Hoog College van Staat", "Kabinet van de Koning",
    "Provincie", "Gemeente", "Waterschap", "Regionaal samenwerkingsorgaan",
    "Grensoverschrijdend regionaal samenwerkingsorgaan", "Provinciale Rekenkamer",
    "Koepelorganisatie", "Politie", "Brandweer", "Caribisch openbaar lichaam",
    "Openbaar lichaam voor beroep en bedrijf",
}
# Abbreviations of three characters or more: "GR", "AR" mean a hundred things.
ABBREVIATION_TYPES = BODY_TYPES - {"Gemeente", "Provincie", "Waterschap"}

SUPPLEMENT_FILE = Path(__file__).resolve().parent / "public_names_supplement.json"


def fetch(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for url, name in SOURCES.values():
        accept = "application/sparql-results+json" if "wikidata" in url else "*/*"
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
        with urllib.request.urlopen(req, timeout=300) as r:
            (directory / name).write_bytes(r.read())

def _clean(name: str | None) -> str:
    return " ".join((name or "").split())

# A woonplaats starting with a particle is often a surname (`De Waal`, `Ten
# Boer`): left out unless a municipality (`De Bilt`) or in the supplement.
PARTICLE_START = ("de ", "den ", "der ", "ter ", "ten ", "te ", "van ", "het ", "'t ")

def _with_bare(names: set[str]) -> set[str]:  # `Bergen (NH.)` is also `Bergen`
    return names | {n.split(" (")[0] for n in names if " (" in n}


def places(directory: Path) -> tuple[set[str], set[str], set[str], int]:
    rows = json.loads((directory / SOURCES["cbs_woonplaatsen"][1]).read_bytes())["value"]
    names = {d["Key"]: _clean(d["Title"]) for d in json.loads(
        (directory / SOURCES["cbs_woonplaatsnamen"][1]).read_bytes())["value"]}
    gemeenten = _with_bare({_clean(r["Naam_2"]) for r in rows})
    provincies = {_clean(r["Naam_4"]) for r in rows}
    alle = _with_bare({names[r["Woonplaatsen"]] for r in rows})
    gemeente_keys = {g.casefold() for g in gemeenten}
    weg = {w for w in alle if w.casefold().startswith(PARTICLE_START)
           and w.casefold() not in gemeente_keys}
    return alle - weg, gemeenten, provincies, len(weg)


# One-word bodies shaped like a surname (`Stark`, `Hecht`) are left out.
GOV_WORD = re.compile(r"(?i)dienst|raad|staat|kamer|fonds|inspectie|politie|defensie"
                      r"|financi|overheid|bureau|archief|commissie|college|schap|autoriteit"
                      r"|agentschap|bank|brandweer|kabinet|rijk|douane")


def _not_a_surname(name: str) -> bool:
    return " " in name or sum(c.isupper() for c in name) >= 2 or bool(GOV_WORD.search(name))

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


REGION_PREFIXES = ("Veiligheidsregio ", "Veiligheids- en Gezondheidsregio ", "GGD ", "Omgevingsdienst ", "Regio ")


def regions(organen: set[str]) -> set[str]:
    """`Veiligheidsregio Twente` -> `Twente` (the pilot's table lists these)."""
    out = {o[len(p):] for o in organen for p in REGION_PREFIXES if o.startswith(p)}
    return {r for r in out if len(r) > 3 and r[0].isupper() and " (" not in r
            and not r.casefold().startswith(PARTICLE_START) and "dienst" not in r}


def countries(directory: Path) -> set[str]:
    data = json.loads((directory / SOURCES["wikidata_landen"][1]).read_bytes())
    return {_clean(b["nl"]["value"]) for b in data["results"]["bindings"]}


def build(directory: Path) -> dict:
    woonplaatsen, gemeenten, provincies, left_out = places(directory)
    landen = countries(directory)
    organen = bodies(directory)
    supplement = json.loads(SUPPLEMENT_FILE.read_text(encoding="utf-8"))
    aanvulling: set[str] = set()
    for entry in supplement:
        if not entry.get("reden", "").strip() or entry.get("kind") not in ("place", "body"):
            raise ValueError(f"supplement entry {entry.get('name')!r}: needs a reden "
                             "and kind 'place' or 'body'")
        (organen if entry["kind"] == "body" else aanvulling).add(entry["name"])
    organen = {o for o in organen if _not_a_surname(o)}
    raws = {key: (directory / name).read_bytes() for key, (_, name) in SOURCES.items()}
    provenance = [{"source": key, "url": url, "file": name, "bytes": len(raws[key]),
                   "sha256": hashlib.sha256(raws[key]).hexdigest()}
                  for key, (url, name) in SOURCES.items()]
    regios = regions(organen) - aanvulling
    return {
        "_over_dit_bestand": [
            "Public names (change public-names-are-not-pii, Mark 2026-12-28): a LOCATION",
            "or ORGANIZATION detection whose whole value is one of these stays readable.",
            "Generated by scripts/build_public_names.py; add to",
            "scripts/public_names_supplement.json (with a reason) and rebuild."],
        "_herkomst": {
            # No build time: a rebuild of the same sources gives the same hash.
            "sources_as_of": "2026-12-28",
            "licences": {"cbs": "CC BY 4.0 (Centraal Bureau voor de Statistiek)",
                         "roo": "CC0 (Register van Overheidsorganisaties)",
                         "wikidata": "CC0"},
            "sources": provenance,
            "supplement": supplement,
            "counts": {"woonplaatsen": len(woonplaatsen), "gemeenten": len(gemeenten),
                       "provincies": len(provincies), "landen": len(landen),
                       "organen": len(organen), "plaatsen_aanvulling": len(aanvulling),
                       "regios": len(regios),
                       "woonplaatsen_left_out_particle": left_out},
        },
        "provincies": sorted(provincies),
        "gemeenten": sorted(gemeenten),
        "woonplaatsen": sorted(woonplaatsen),
        "landen": sorted(landen),
        "organen": sorted(organen),
        "plaatsen_aanvulling": sorted(aanvulling),
        "regios": sorted(regios),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("download_dir", type=Path)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    _ = args.fetch and fetch(args.download_dir)
    data = build(args.download_dir)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(json.dumps(data["_herkomst"]["counts"]), file=sys.stderr)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
