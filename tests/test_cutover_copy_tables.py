# SPDX-License-Identifier: MIT
"""tasks.md "1. The copy": the table map copies every scenario correctly."""
from __future__ import annotations

from cutover_copy_fixtures import (ACTIVE_KEY_ID, BACKFILLED_TOKEN, MAPPING_PSEUDONYM,
                                   MINTED_TOKEN, RETIRED_KEY_ID, SEALED_OBJECT_KEY,
                                   UNSEALED_OBJECT_KEY, build_sides, seed)
from wordsworth.cutover_copy_tables import copy_all
from wordsworth.keys import DEFAULT_DOMAIN
from wordsworth.keyservice.models import (DocumentKeyRecord, DocumentToken,
                                          KeyVaultRecord, KnownDocument, PiiMapping)


def test_copy_all_copies_every_row(session_factory, keyservice_database_url,
                                   keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seeded = seed(session_factory, transit_for=sides.wordsworth_transit_for,
                 objects=sides.wordsworth_objects)

    with session_factory() as ws, keyservice_session_factory() as svc:
        counts = copy_all(ws, svc)
        svc.commit()

        live = svc.get(KnownDocument, seeded.live_id)
        assert live is not None
        assert live.domain == "acme"
        assert live.deleted_at is None

        deleted = svc.get(KnownDocument, seeded.deleted_id)
        assert deleted is not None
        assert deleted.deleted_at is not None

        legacy = svc.get(KnownDocument, seeded.legacy_id)
        assert legacy is not None
        assert legacy.domain == DEFAULT_DOMAIN

        active = svc.get(KeyVaultRecord, ACTIVE_KEY_ID)
        retired = svc.get(KeyVaultRecord, RETIRED_KEY_ID)
        assert active is not None and active.status == "active"
        assert retired is not None and retired.status == "retired"

        mapping = svc.get(PiiMapping, MAPPING_PSEUDONYM)
        assert mapping is not None

        sealed_row = svc.get(DocumentKeyRecord, SEALED_OBJECT_KEY)
        unsealed_row = svc.get(DocumentKeyRecord, UNSEALED_OBJECT_KEY)
        assert sealed_row is not None and sealed_row.sealed_at is not None
        assert unsealed_row is not None and unsealed_row.sealed_at is None

        minted = svc.get(DocumentToken, (seeded.live_id, MINTED_TOKEN))
        backfilled = svc.get(DocumentToken, (seeded.live_id, BACKFILLED_TOKEN))
        assert minted is not None and minted.source == "copied_minted"
        assert backfilled is not None and backfilled.source == "copied_backfilled"

    assert counts["known_documents"] == 3
    assert counts["key_vault"] == 2
    assert counts["pii_mappings"] == 1
    assert counts["document_keys"] == 2
    assert counts["document_tokens_copied_minted"] == 1
    assert counts["document_tokens_copied_backfilled"] == 1


def test_copy_all_is_idempotent(session_factory, keyservice_database_url,
                                keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)

    with session_factory() as ws, keyservice_session_factory() as svc:
        first = copy_all(ws, svc)
        second = copy_all(ws, svc)
        svc.commit()

    assert first["known_documents"] == 3
    assert second["known_documents"] == 0
    assert second["key_vault"] == 0
