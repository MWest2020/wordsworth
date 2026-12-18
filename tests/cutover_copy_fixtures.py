# SPDX-License-Identifier: MIT
"""Shared setup for the `cutover_copy` tests (design.md "Tests"): seeding
wordsworth with a live document, a deleted one, a legacy one without a
domain in its register record, minted and backfilled registry rows, a
retired and an active key, and a sealed and an unsealed key row; and
building a `Sides` over `FakeTransit`/`InMemoryObjectStore` instead of
settings. Plain functions, not pytest fixtures -- the pattern of
`key_operations_fixtures.py`."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from wordsworth import audit, pseudonym_registry
from wordsworth.crypto import encrypt
from wordsworth.cutover_copy_keys import Sides
from wordsworth.document_keys import DocumentKeys as WordsworthDocumentKeys
from wordsworth.keyservice.doc_keys import DocumentKeys as ServiceDocumentKeys
from wordsworth.models import Document, PiiMapping
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.originals_store import OriginalsStore
from wordsworth.pipeline import register, transition
from wordsworth.states import State
from wordsworth.transit import FakeTransit, PostgresKeyVaultStore

MINTED_TOKEN = "[PERSON:11111111]"
BACKFILLED_TOKEN = "[EMAIL:22222222]"
ACTIVE_KEY_ID = "activekey001"
RETIRED_KEY_ID = "retiredkey01"
MAPPING_PSEUDONYM = "[PERSON:deadbeef]"
SEALED_OBJECT_KEY = "documents/live-sealed"
UNSEALED_OBJECT_KEY = "documents/live-unsealed"


@dataclass
class Seed:
    live_id: UUID
    deleted_id: UUID
    legacy_id: UUID


def seed(session_factory, *, transit_for, objects) -> Seed:
    """Seed wordsworth's database with every scenario `copy_all` and
    `verify` need to prove themselves against. Commits."""
    keys = WordsworthDocumentKeys(transit_for)
    originals = OriginalsStore(objects, keys)
    with session_factory() as session:
        live = register(session, "documents/live", domain="acme")
        deleted = register(session, "documents/deleted", domain="acme")
        transition(session, deleted.id, State.FAILED, step="profile", payload={})
        transition(session, deleted.id, State.DELETED, step="delete", payload={})

        legacy = Document(object_key="documents/legacy")
        session.add(legacy)
        session.flush()
        # No "domain" key, as a register record predating that column.
        audit.append(session, document_id=legacy.id, from_state=None,
                     to_state=State.REGISTERED.value, step="register", payload={})

        vault = PostgresKeyVaultStore(session)
        vault.put(ACTIVE_KEY_ID, "acme/PERSON", transit_for("wordsworth").wrap(b"a" * 32),
                  "active")
        vault.put(RETIRED_KEY_ID, "acme/PERSON", transit_for("wordsworth").wrap(b"b" * 32),
                  "retired")

        ciphertext, nonce = encrypt(b"a" * 32, "Jan Jansen")
        session.add(PiiMapping(pseudonym=MAPPING_PSEUDONYM, ciphertext=ciphertext,
                               nonce=nonce, key_id=ACTIVE_KEY_ID, norm_version=None,
                               created_at=datetime.now(timezone.utc)))

        pseudonym_registry.register(session, live.id, MINTED_TOKEN,
                                    source=pseudonym_registry.MINTED)
        pseudonym_registry.register(session, live.id, BACKFILLED_TOKEN,
                                    source=pseudonym_registry.BACKFILLED)

        originals.put_original(session, live.id, SEALED_OBJECT_KEY, b"%PDF-1 sealed original")
        keys.mint(session, live.id, UNSEALED_OBJECT_KEY, "acme")

        session.commit()
        return Seed(live_id=live.id, deleted_id=deleted.id, legacy_id=legacy.id)


def build_sides(wordsworth_session_factory, keyservice_session_factory, *,
                objects=None, wordsworth_transit_for=None,
                service_transit_for=None) -> Sides:
    wordsworth_transit_for = wordsworth_transit_for or (lambda kek: FakeTransit())
    service_transit_for = service_transit_for or (lambda kek: FakeTransit())
    objects = objects if objects is not None else InMemoryObjectStore()
    return Sides(
        wordsworth_sessions=wordsworth_session_factory,
        service_sessions=keyservice_session_factory,
        wordsworth_transit_for=wordsworth_transit_for,
        service_transit_for=service_transit_for,
        wordsworth_vault_kek="wordsworth",
        service_vault_kek="wordsworth",
        wordsworth_doc_keys=WordsworthDocumentKeys(wordsworth_transit_for),
        service_doc_keys=ServiceDocumentKeys(service_transit_for),
        wordsworth_objects=objects,
    )
