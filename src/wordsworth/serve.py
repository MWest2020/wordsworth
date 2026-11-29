"""Production ASGI composition root.

``create_app()`` with no args serves only ``/health`` — each route is registered
per injected dependency. This wires the real backends from config so
``uvicorn wordsworth.serve:app`` serves the full read surface (document state,
metrics, search, hybrid, ask).

Backends are lazy (constructed here, connected on first request), so importing
this module performs no network I/O — the pod starts even when a backend is
briefly unavailable, and individual requests fail-hard per the invariants. The
API needs no object-store or anonymizer (ingestion does, not serving).

Schema creation (``init_schema``) is a separate one-shot step
(``wordsworth-init``), deliberately not run here: serving must not require DDL
privileges on every start.
"""
from __future__ import annotations

from fastapi import FastAPI

from .api import create_app
from .config import settings
from .db import make_engine, make_session_factory
from .embedder import OllamaEmbedder
from .generator import OllamaGenerator
from .key_operations_config import check_startup
from .opensearch_index import OpenSearchIndex
from .structured_log import configure_logging


def build_app() -> FastAPI:
    """Wire ``create_app`` to the real backends resolved from config.

    The write path (``POST /ingest``) is wired only when S3 credentials are
    configured — it needs the object store + the OpenAnonymiser driver. Without
    creds the app serves the read surface only, so importing this module never
    requires secrets."""
    # Before anything else is built (key-service-cutover-seam): an unknown
    # WORDSWORTH_KEY_OPERATIONS, or `service` before a caller is wired to it,
    # must refuse to start rather than silently do nothing.
    check_startup()
    # The pipeline's JSON lines (transitions at INFO, retries at WARNING) go to
    # stderr. Until 2026-09-26 nothing called this in production: transitions
    # were written and never printed, and retries only got out through
    # Python's last-resort handler. Here and not in create_app, so the tests
    # keep their own logging.
    configure_logging()
    engine = make_engine()
    session_factory = make_session_factory(engine)

    # One process-lifetime `transit_for` (ADR-0008 + ADR-0002): building it does
    # no OpenBao I/O (only a closure), so it is safe unconditionally and lets the
    # originals seal/unwrap cache and the reversible key provider share one
    # OpenBao Transit client per KEK name.
    from .transit import transit_factory

    transit_for = transit_factory(settings.openbao_url, settings.openbao_token)

    store = None
    anonymizer = None
    if settings.s3_access_key and settings.s3_secret_key:
        from .document_keys import DocumentKeys
        from .object_store import S3ObjectStore
        from .originals_store import OriginalsStore

        # originals-ingest-switch: every new original is sealed (ADR-0008), in
        # both pseudonymisation modes — one `OriginalsStore` for the write path.
        store = OriginalsStore(S3ObjectStore.from_config(), DocumentKeys(transit_for))

    # Reversible mode (ADR-0002): pseudonymise with durable keyed tokens and mount
    # the key-gated reveal route. The durable key provider is ONE process-lifetime
    # object over a session-factory-backed vault, so its unwrap cache warms across
    # requests and the single-active-key invariant is enforced once; no OpenBao
    # I/O happens at import (the pod boots even if OpenBao is briefly sealed).
    # Default (off) keeps the irreversible OpenAnonymiser driver and no reveal.
    reversible: dict = {}
    if settings.reversible_mode:
        reversible = _reversible_wiring(session_factory, transit_for)
    elif store is not None:
        from .detection_lists import DetectionLists
        from .openanonymiser_driver import OpenAnonymiserAnonymizer

        anonymizer = OpenAnonymiserAnonymizer(
            lists=DetectionLists.load(settings.detection_lists_dir))

    # Rate-limit buckets in Postgres: with more than one replica, per-process
    # buckets would hand every client one bucket per replica (hoge-beschikbaarheid).
    from .rate_limit import limiters_from_settings

    app = create_app(
        session_factory=session_factory,
        rate_limiters=limiters_from_settings(settings, session_factory=session_factory),
        search_index=OpenSearchIndex.from_config(),
        embedder=OllamaEmbedder.from_config(),
        generator=OllamaGenerator.from_config(),
        store=store,
        anonymizer=anonymizer,
        **reversible,
    )
    # The surface `tests/test_originals_switch.py` and the reviewer check against
    # — no private attribute reaches outside this module for that proof.
    app.state.store = store
    app.state.transit_for = transit_for
    return app


def _reversible_wiring(session_factory, transit_for) -> dict:
    """`create_app` kwargs for reversible mode. `transit_for` is the one shared
    OpenBao Transit factory `build_app` built (originals-ingest-switch) — and ONE
    process-lifetime `DurableKeyProvider` over a session-factory-backed vault —
    the unwrap cache persists across requests and the single-active-key
    invariant is enforced by one provider. Only the mapping/grant stores stay
    per-request (session-bound). No OpenBao call happens here — only per request."""
    from .detection_lists import DetectionLists
    from .grants import PostgresGrantStore
    from .keys import DEFAULT_DOMAIN, DurableKeyProvider
    from .mapping_store import PostgresMappingStore
    from .pseudonymizer import ReversibleAnonymizer
    from .transit import SessionFactoryKeyVaultStore

    transit = transit_for(settings.transit_kek_name)
    key_provider = DurableKeyProvider(
        SessionFactoryKeyVaultStore(session_factory), transit, settings.key_cache_ttl
    )

    lists = DetectionLists.load(settings.detection_lists_dir)  # hash-pinned lists

    def anonymizer(session, domain=DEFAULT_DOMAIN):
        return ReversibleAnonymizer(key_provider, PostgresMappingStore(session),
                                    domain=domain, lists=lists)

    return {
        "anonymizer_factory": anonymizer,
        "key_provider": key_provider,  # singleton — shared with the reveal route
        "grant_store_factory": lambda session: PostgresGrantStore(session),
    }


app = build_app()
