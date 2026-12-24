# SPDX-License-Identifier: MIT
"""Shared seed and ``Sides`` builder for the cutover-copy tests (design.md
"Tests"). Not copied between files -- every ``test_cutover_copy_*.py``
imports this module instead."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import pytest
from sqlalchemy.orm import close_all_sessions

from wordsworth import (audit, cutover_copy, cutover_copy_keys, maintenance,
                        originals_envelope, pipeline)
from wordsworth.crypto import encrypt
from wordsworth.document_keys import DocumentKeyRecord as WordsworthDocumentKeyRecord
from wordsworth.document_keys import DocumentKeys as WordsworthDocumentKeys
from wordsworth.keys import DurableKeyProvider
from wordsworth.models import Document, DocumentPseudonym, DocumentText, PiiMapping
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.pseudonym_registry import BACKFILLED, MINTED
from wordsworth.states import State
from wordsworth.transit import FakeTransit
from wordsworth.transit import PostgresKeyVaultStore as WordsworthVaultStore

LIVE_TOKEN = "[PERSON:aaaaaaaa]"
BACKFILLED_TOKEN = "[EMAIL:bbbbbbbb]"
MAPPING_PSEUDONYM = "[BSN:cccccccc]"
MAPPING_PLAINTEXT = "123456782"
SEALED_OBJECT_KEY = "documents/live-original"
UNSEALED_OBJECT_KEY = "documents/legacy-original"
SEALED_PLAINTEXT = b"the original pdf bytes"
ROGUE_TOKEN = "[ROGUE:deadbeef]"


@pytest.fixture(autouse=True)
def close_sessions():
    """Close every session a test left open. A test that opens ``Sides``
    and fails mid-run would otherwise keep a transaction open, and the next
    test's ``drop_all`` waits on its locks for ever. Imported by each
    ``test_cutover_copy_*.py``, so it is active there only."""
    yield
    close_all_sessions()


@dataclass
class Seed:
    live_id: object
    deleted_id: object
    legacy_id: object
    active_key_id: str
    retired_key_id: str


def seed(session, objects, wordsworth_transit) -> Seed:
    """A live document, a deleted one, a legacy one without a domain in its
    register record, minted and backfilled registry rows, a retired and an
    active key, and a sealed and an unsealed key row. The caller commits."""
    live = pipeline.register(session, "documents/live", domain="dienst-a")
    deleted = pipeline.register(session, "documents/deleted", domain="dienst-a")
    pipeline.transition(session, deleted.id, State.DELETED, step="delete")

    legacy = Document(object_key="documents/legacy")
    session.add(legacy)
    session.flush()
    audit.append(session, document_id=legacy.id, from_state=None,
                 to_state=State.REGISTERED.value, step="register", payload={})

    session.add(DocumentText(document_id=live.id,
                             anonymized_text=f"tekst met {LIVE_TOKEN} erin"))
    now = datetime.now(timezone.utc)
    session.add(DocumentPseudonym(document_id=live.id, pseudonym=LIVE_TOKEN,
                                  source=MINTED, created_at=now))
    session.add(DocumentPseudonym(document_id=live.id, pseudonym=BACKFILLED_TOKEN,
                                  source=BACKFILLED, created_at=now))

    keys = DurableKeyProvider(WordsworthVaultStore(session), wordsworth_transit)
    first = keys.current_key()  # becomes retired below
    second = keys.rotate()  # the new active key

    ciphertext, nonce = encrypt(second.material, MAPPING_PLAINTEXT)
    session.add(PiiMapping(pseudonym=MAPPING_PSEUDONYM, ciphertext=ciphertext, nonce=nonce,
                           key_id=second.id, norm_version=None, created_at=now))

    originals = WordsworthDocumentKeys(lambda _kek: wordsworth_transit)
    sealed_data_key = originals.mint(session, live.id, SEALED_OBJECT_KEY, "dienst-a")
    sealed_bytes = originals_envelope.seal(sealed_data_key.material, sealed_data_key.key_id,
                                           SEALED_OBJECT_KEY, SEALED_PLAINTEXT)
    objects.put(SEALED_OBJECT_KEY, sealed_bytes)
    row = session.get(WordsworthDocumentKeyRecord, SEALED_OBJECT_KEY)
    row.sealed_at = datetime.now(timezone.utc)
    session.flush()

    originals.mint(session, legacy.id, UNSEALED_OBJECT_KEY, "_global")  # left unsealed

    return Seed(live_id=live.id, deleted_id=deleted.id, legacy_id=legacy.id,
               active_key_id=second.id, retired_key_id=first.id)


def make_sides(wordsworth_session, service_session, objects, *,
              wordsworth_transit, service_transit) -> cutover_copy.Sides:
    keys = cutover_copy_keys.from_fake(wordsworth_session, service_session,
                                       wordsworth_transit=wordsworth_transit,
                                       service_transit=service_transit)
    return cutover_copy.Sides(
        wordsworth=wordsworth_session, service=service_session, objects=objects,
        wordsworth_keys=keys.wordsworth_mappings, service_keys=keys.service_mappings,
        wordsworth_originals=keys.wordsworth_originals,
        service_originals=keys.service_originals)


def seeded_sides(session_factory, keyservice_session_factory, *, corrupt=False,
                 maintenance_on=False):
    """Seed wordsworth, optionally with an orphan token in the live text
    (check 6 fails) and maintenance on, and wire fresh ``Sides``. Returns
    ``(sides, seeded, objects, transit)``."""
    objects = InMemoryObjectStore()
    transit = FakeTransit()
    with session_factory() as s:
        seeded = seed(s, objects, transit)
        if corrupt:
            s.get(DocumentText, seeded.live_id).anonymized_text += f" {ROGUE_TOKEN}"
        if maintenance_on:
            maintenance.switch_on(s, actor="mark")
        s.commit()
    sides = make_sides(session_factory(), keyservice_session_factory(), objects,
                       wordsworth_transit=transit, service_transit=transit)
    return sides, seeded, objects, transit
