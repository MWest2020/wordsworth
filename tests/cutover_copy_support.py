# SPDX-License-Identifier: MIT
"""Shared setup for the cutover-copy tests (design.md "Tests"): building
``Sides`` over both test databases, and seeding wordsworth with one of each
kind of row the table map has a rule for. Plain functions, not pytest
fixtures -- the ``key_operations_fixtures.py`` convention."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from wordsworth import audit, pipeline, pseudonym_registry
from wordsworth.crypto import encrypt
from wordsworth.cutover_copy import Sides
from wordsworth.cutover_copy_keys import build_key_paths
from wordsworth.document_keys import DocumentKeyRecord
from wordsworth.keyservice import db as keyservice_db
from wordsworth.models import Document, DocumentPseudonym, DocumentText, PiiMapping
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.originals_envelope import seal
from wordsworth.states import State
from wordsworth.transit import FakeTransit

DOMAIN = "acme"
SCOPE = "acme/PERSON"
LIVE_PSEUDONYM = "[PERSON:aaaaaaaa]"
BACKFILLED_PSEUDONYM = "[ORG:bbbbbbbb]"
LIVE_TEXT = f"Aanvrager {LIVE_PSEUDONYM} klaar."
SEALED_KEY = "documents/sealed-object"
UNSEALED_KEY = "documents/unsealed-object"
SEALED_PLAINTEXT = b"sealed original pdf bytes"


def build_sides(session_factory, keyservice_database_url, keyservice_session_factory, *,
                objects=None) -> Sides:
    objects = objects if objects is not None else InMemoryObjectStore()
    service_session_factory = keyservice_db.make_session_factory(
        keyservice_db.make_engine(keyservice_database_url))
    key_paths = build_key_paths(wordsworth_transit_for=lambda kek: FakeTransit(),
                                service_transit_for=lambda kek: FakeTransit())
    return Sides(
        wordsworth_session_factory=session_factory,
        service_session_factory=service_session_factory,
        key_paths=key_paths, objects=objects,
        service_database_url=keyservice_database_url,
        service_openbao_url="http://fake-openbao", service_openbao_token="fake-token")


@dataclass(frozen=True)
class SeedIds:
    live: object
    deleted: object
    legacy: object


def seed(session_factory, sides: Sides) -> SeedIds:
    """One live document (with a minted and a backfilled pseudonym, an
    active and a retired key, a sealed and an unsealed key row), one
    deleted document, and one legacy document whose register record carries
    no domain."""
    with session_factory() as session:
        live = pipeline.register(session, "documents/live", domain=DOMAIN)
        session.merge(DocumentText(document_id=live.id, anonymized_text=LIVE_TEXT))
        pseudonym_registry.link(session, live.id, LIVE_TEXT)
        session.add(DocumentPseudonym(
            document_id=live.id, pseudonym=BACKFILLED_PSEUDONYM,
            source=pseudonym_registry.BACKFILLED, created_at=datetime.now(timezone.utc)))

        ws_keys = sides.key_paths.wordsworth_keys(session)
        ws_keys.current_key(SCOPE)
        active = ws_keys.rotate(SCOPE)  # retires the first, mints a second active
        session.add(PiiMapping(pseudonym=LIVE_PSEUDONYM, key_id=active.id,
                               created_at=datetime.now(timezone.utc),
                               **dict(zip(("ciphertext", "nonce"),
                                         encrypt(active.material, "Jan Jansen")))))

        ws_doc_keys = sides.key_paths.wordsworth_document_keys()
        sealed_dek = ws_doc_keys.mint(session, live.id, SEALED_KEY, DOMAIN)
        sides.objects.put(SEALED_KEY, seal(sealed_dek.material, sealed_dek.key_id,
                                           SEALED_KEY, SEALED_PLAINTEXT))
        session.get(DocumentKeyRecord, SEALED_KEY).sealed_at = datetime.now(timezone.utc)
        ws_doc_keys.mint(session, live.id, UNSEALED_KEY, DOMAIN)

        deleted = pipeline.register(session, "documents/deleted", domain=DOMAIN)
        pipeline.transition(session, deleted.id, State.DELETED, step="delete")

        legacy = Document(object_key="documents/legacy")
        session.add(legacy)
        session.flush()
        audit.append(session, document_id=legacy.id, from_state=None,
                     to_state=State.REGISTERED.value, step="register",
                     payload={"source_sha256": None})

        session.commit()
        return SeedIds(live=live.id, deleted=deleted.id, legacy=legacy.id)
