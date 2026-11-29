"""Production corpus ingestion — the full Wordsworth straat on real corpora.

Walks a directory of PDFs and drives each through
``ingest → OCR recovery (if scanned) → anonymize → store → index``, wired to the
sovereign backends from config: the S3 object store, the OpenAnonymiser GLiNER
service (``WORDSWORTH_OPENANONYMISER_URL``) for entity PII, OpenSearch, and
Ollama (bge-m3) embeddings.

Unlike the eval harness this uses the real S3 store and the OpenAnonymiser
anonymizer (not the regex-only ``DeterministicAnonymizer`` default). Every
failure is loud — no clear-text pass-through, no silent skip.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import maintenance
from .db import make_engine, make_session_factory
from .document_keys import OriginalsKeyUnavailable
from .embedder import OllamaEmbedder
from .object_store import S3ObjectStore
from .openanonymiser_driver import OpenAnonymiserAnonymizer
from .opensearch_index import OpenSearchIndex
from .originals_io import originals_from_config
from .models import Document
from .ingest_lock import IngestRaceError
from .pipeline import dossiers_of, ingest, process
from .recovery import recover
from .states import State


def ingest_corpus(corpus_dir: Path, dossier: str) -> list[tuple[str, State | None]]:
    """Ingest every ``*.pdf`` in ``corpus_dir`` through the full straat.

    Returns ``(filename, terminal_state)`` per document, ``None`` for a file
    ingest refused (`IngestRaceError`). Backends are the real
    sovereign ones resolved from config; the anonymizer is the OpenAnonymiser
    GLiNER driver (structured PII via the deterministic pass it composes, entity
    PII via the service)."""
    engine = make_engine()
    session_factory = make_session_factory(engine)
    maintenance.refuse_if_on_factory(session_factory)
    store = originals_from_config(S3ObjectStore.from_config())
    anonymizer = OpenAnonymiserAnonymizer()
    index = OpenSearchIndex.from_config()
    embedder = OllamaEmbedder.from_config()
    index.ensure_ready()

    results: list[tuple[str, State | None]] = []
    for pdf in sorted(corpus_dir.glob("*.pdf")):
        maintenance.refuse_if_on_factory(session_factory)
        with session_factory() as session:
            try:
                doc = ingest(session, store, pdf.read_bytes(), filename=pdf.name,
                             dossier=dossier)
            except IngestRaceError as exc:
                # Refused before any write; the ids are in the log (#452).
                # No state (None): it counts as not indexed, and the run goes on.
                session.rollback()
                results.append((pdf.name, None))
                print(f"{pdf.name}: refused: {exc.public}", file=sys.stderr)
                continue
            session.commit()
            state = process(session, doc.id, store, anonymizer=anonymizer,
                            search_index=index, embedder=embedder)
            session.commit()
            if state == State.UNPROCESSABLE_OCR:
                # Scanned page: OCR to a text layer, then resume the straat.
                state = recover(session, doc.id, store)
                session.commit()
                if state == State.SUPERSEDED:
                    # Its OCR'd PDF is already a document, which now holds the
                    # dossiers (one-document-per-object).
                    owner = session.get(Document, doc.id).superseded_by
                    index.set_dossiers(str(owner), dossiers_of(session, owner))
                else:
                    state = process(session, doc.id, store, anonymizer=anonymizer,
                                    search_index=index, embedder=embedder)
                    session.commit()
            results.append((pdf.name, state))
            print(f"{pdf.name}: {state.value}")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingest a PDF corpus through the full Wordsworth straat "
                    "(anonymize via the OpenAnonymiser GLiNER service)."
    )
    parser.add_argument("--corpus-dir", required=True, type=Path,
                        help="Directory of *.pdf files to ingest.")
    # Required, with no default: a document in no dossier is invisible to every
    # scoped search, so an optional flag would quietly make unfindable documents.
    parser.add_argument("--dossier", required=True,
                        help="The dossier these documents belong to.")
    parser.add_argument("--manifest", type=Path,
                        help="Manifest JSONL pairing each PDF with its "
                             "recorded url/fetched_at/sha256 (see "
                             "docs/reference/ingest.md). Stricter: an unlisted "
                             "or mismatched file aborts before any ingest, "
                             "provenance is read back and compared after each "
                             "ingest, and WORDSWORTH_BACKEND_ENV must be "
                             "'homelab'.")
    args = parser.parse_args(argv)
    if not args.corpus_dir.is_dir():
        print(f"corpus-dir not found: {args.corpus_dir}", file=sys.stderr)
        return 2

    if args.manifest is not None:
        from .ingest_manifest import ingest_manifest_corpus

        try:
            outcomes = ingest_manifest_corpus(args.corpus_dir, args.dossier,
                                              args.manifest)
        except maintenance.MaintenanceOn as exc:
            print(str(exc), file=sys.stderr)
            return 75
        except OriginalsKeyUnavailable:
            print("key service unavailable", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"manifest run refused: {exc}", file=sys.stderr)
            return 1
        ok = sum(1 for o in outcomes if o.ok)
        print(f"\n{ok}/{len(outcomes)} indexed with provenance confirmed")
        return 0 if outcomes and ok == len(outcomes) else 1

    try:
        results = ingest_corpus(args.corpus_dir, args.dossier)
    except maintenance.MaintenanceOn as exc:
        print(str(exc), file=sys.stderr)
        return 75
    except OriginalsKeyUnavailable:
        print("key service unavailable", file=sys.stderr)
        return 1
    indexed = sum(1 for _, s in results if s == State.INDEXED)
    print(f"\n{indexed}/{len(results)} indexed")
    return 0 if results and indexed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
