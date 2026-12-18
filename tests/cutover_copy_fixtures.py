# SPDX-License-Identifier: MIT
"""Shared seed data for the cutover-copy tests (design.md "Tests"): one of
everything the table map and the six checks touch. Plain functions, not
pytest fixtures -- the pattern of `key_operations_fixtures.py`."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from wordsworth import audit
from wordsworth.crypto import encrypt
from wordsworth.cutover_copy import Sides
from wordsworth.cutover_copy_keys import KeyPaths
from wordsworth.keys import DEFAULT_DOMAIN
from wordsworth.models import Document, DocumentPseudonym, DocumentText, PiiMapping
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.originals_store import OriginalsStore
from wordsworth.pipeline import register, transition
from wordsworth.pseudonym_registry import BACKFILLED, MINTED
from wordsworth.states import State
from wordsworth.transit import FakeTransit

MINTED_TOKEN = "[PERSON:aaaaaaaa]"
BACKFILLED_TOKEN = "[PERSON:bbbbbbbb]"


def fake_key_paths(*, service_transit=None, service_transit_for=None) -> KeyPaths:
    """Both key paths over `FakeTransit`'s default KEK, so wordsworth's
    wrapped bytes unwrap on the service's side unchanged -- the happy path
    every test starts from. A mismatch test overrides a service callable."""
    return KeyPaths(
        wordsworth_transit=FakeTransit(),
        service_transit=service_transit if service_transit is not None else FakeTransit(),
        wordsworth_transit_for=lambda kek: FakeTransit(),
        service_transit_for=service_transit_for or (lambda kek: FakeTransit()))


def build_sides(wordsworth_session_factory, keyservice_session_factory, *,
                key_paths=None, objects=None) -> Sides:
    return Sides(
        wordsworth_session_factory=wordsworth_session_factory,
        service_session_factory=keyservice_session_factory,
        key_paths=key_paths or fake_key_paths(),
        objects=objects or InMemoryObjectStore())


def _register_legacy(session, object_key: str) -> Document:
    """A document from before domains existed: a `register` record whose
    payload carries no `domain` key at all, unlike `pipeline.register`."""
    doc = Document(object_key=object_key)
    session.add(doc)
    session.flush()
    audit.append(session, document_id=doc.id, from_state=None,
                 to_state=State.REGISTERED.value, step="register", payload={})
    return doc


def seed_clean(session_factory, objects, key_paths: KeyPaths) -> dict:
    """One live document (a minted and a backfilled pseudonym, a sealed and
    an unsealed key row), one deleted document, one legacy document (no
    domain in its register record), and an active and a retired vault key.
    Returns the ids and tokens a test asserts against."""
    with session_factory() as session:
        w_keys = key_paths.wordsworth_mapping_keys(session)
        retired = w_keys.current_key()
        active = w_keys.rotate()

        live = register(session, f"documents/{uuid.uuid4().hex}", domain="acme")
        deleted = register(session, f"documents/{uuid.uuid4().hex}", domain="acme")
        legacy = _register_legacy(session, f"documents/{uuid.uuid4().hex}")
        transition(session, deleted.id, State.DELETED, step="cutover_copy_test_delete")

        text = f"Tekst met {MINTED_TOKEN} en {BACKFILLED_TOKEN}."
        session.add(DocumentText(document_id=live.id, anonymized_text=text))
        now = datetime.now(timezone.utc)
        for pseudonym, source in ((MINTED_TOKEN, MINTED), (BACKFILLED_TOKEN, BACKFILLED)):
            ciphertext, nonce = encrypt(active.material, f"waarde voor {pseudonym}")
            session.add(PiiMapping(pseudonym=pseudonym, ciphertext=ciphertext, nonce=nonce,
                                   key_id=active.id, created_at=now))
            session.add(DocumentPseudonym(document_id=live.id, pseudonym=pseudonym,
                                          source=source, created_at=now))

        originals = OriginalsStore(objects, key_paths.wordsworth_originals_keys())
        sealed_object_key = f"originals/{uuid.uuid4().hex}"
        originals.put_original(session, live.id, sealed_object_key, b"plain pdf bytes")
        unsealed_object_key = f"originals/{uuid.uuid4().hex}"
        key_paths.wordsworth_originals_keys().mint(session, live.id, unsealed_object_key, "acme")

        session.commit()

    return {
        "live_id": live.id, "deleted_id": deleted.id, "legacy_id": legacy.id,
        "legacy_domain": DEFAULT_DOMAIN,
        "minted_token": MINTED_TOKEN, "backfilled_token": BACKFILLED_TOKEN,
        "active_key_id": active.id, "retired_key_id": retired.id,
        "sealed_object_key": sealed_object_key, "unsealed_object_key": unsealed_object_key,
    }
