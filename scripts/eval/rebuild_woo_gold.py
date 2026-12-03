# SPDX-License-Identifier: MIT
"""Rebuild a PII gold file from published Woo PDFs plus committed offsets.

The repository holds no document text, not even public text: only offsets and
hashes (`docs/reference/pii-gold-woo.md`). This script turns those back into
the ordinary gold format (`id`, `text`, `entities`) that
`wordsworth.eval.pii_run` and `overdetection_run` read:

    uv run python scripts/eval/rebuild_woo_gold.py GOLD_OFFSETS HERKOMST OUT \
        [--cache DIR]

Every step that could shift a span is checked, and a mismatch stops the run:
the PDF must match the sha256 in provenance, and the excerpt cut from the
extracted text must match the sha256 in the offsets file. A changed PDF or a
changed extractor is a hard error, never a gold file whose spans quietly point
at other words.

Write OUT outside the repository: it holds document text.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

UA = "wordsworth-corpus/0.1 (+https://github.com/MWest2020/wordsworth)"
PAUZE = 1.0


class GoldMismatch(Exception):
    """A PDF or an excerpt is not the one the gold was annotated on."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def excerpt(text: str, record: dict) -> str:
    """Cut the annotated excerpt out of the extracted text and prove it is the
    same one: its hash must match, and every span must fall inside it."""
    part = text[record["start"]:record["end"]]
    if sha256(part.encode("utf-8")) != record["sha256"]:
        raise GoldMismatch(f"{record['id']}: excerpt sha256 differs "
                           "(different PDF bytes or a changed extractor)")
    for e in record["entities"]:
        if not 0 <= e["start"] < e["end"] <= len(part):
            raise GoldMismatch(f"{record['id']}: span {e['start']}-{e['end']} "
                               "outside the excerpt")
    return part


def gold_line(record: dict, text: str) -> dict:
    """One line in the format `wordsworth.eval.pii.load_gold` reads."""
    return {"id": record["id"], "text": excerpt(text, record),
            "entities": [{"start": e["start"], "end": e["end"], "type": e["type"]}
                         for e in record["entities"]]}


def _download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def fetch_pdf(prov: dict, cache: Path | None) -> bytes:
    """The PDF bytes, from the cache when present, else from its public URL;
    either way only when they match provenance."""
    path = cache / prov["bestand"] if cache else None
    if path is not None and path.exists():
        data, origin = path.read_bytes(), f"cached copy {path}"
    else:
        time.sleep(PAUZE)
        data, origin = _download(prov["bron"]), prov["bron"]
    if sha256(data) != prov["sha256"]:
        raise GoldMismatch(f"{prov['bestand']}: PDF sha256 differs from provenance "
                           f"({origin})")
    if path is not None and not path.exists():
        path.write_bytes(data)          # only verified bytes reach the cache
    return data


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def rebuild(offsets: list[dict], herkomst: list[dict], extract, fetch) -> list[dict]:
    """Pure core: `extract(pdf_bytes) -> text`, `fetch(prov) -> pdf_bytes`."""
    by_file: dict[str, dict] = {}
    for p in herkomst:
        if p["bestand"] in by_file:
            raise GoldMismatch(f"{p['bestand']}: listed twice in provenance")
        by_file[p["bestand"]] = p
    out = []
    for record in offsets:
        prov = by_file.get(record["file"])
        if prov is None:
            raise GoldMismatch(f"{record['id']}: {record['file']} has no provenance")
        out.append(gold_line(record, extract(fetch(prov))))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rebuild_woo_gold.py")
    ap.add_argument("offsets", type=Path, help="committed *.gold.jsonl (offsets only)")
    ap.add_argument("herkomst", type=Path, help="committed *.herkomst.jsonl")
    ap.add_argument("out", type=Path, help="gold JSONL with text; keep it out of git")
    ap.add_argument("--cache", type=Path, default=None, help="directory for the PDFs")
    a = ap.parse_args(argv)
    from wordsworth.extraction import extract_text

    if a.cache:
        a.cache.mkdir(parents=True, exist_ok=True)
    try:
        lines = rebuild(_jsonl(a.offsets), _jsonl(a.herkomst), extract_text,
                        lambda prov: fetch_pdf(prov, a.cache))
    except GoldMismatch as e:
        print(f"[gold] refused: {e}", file=sys.stderr)
        return 1
    with a.out.open("w", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    spans = sum(len(line["entities"]) for line in lines)
    print(f"[gold] {len(lines)} documents, {spans} spans -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
