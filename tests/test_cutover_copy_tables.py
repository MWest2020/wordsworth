# SPDX-License-Identifier: MIT
"""`cutover_copy_tables.copy_all`: the table map (design.md), proved against
one of everything it has to carry over."""
from __future__ import annotations

from sqlalchemy import select

from wordsworth.cutover_copy_tables import copy_all
from wordsworth.keyservice.models import DocumentToken, KnownDocument
from wordsworth.keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.keyservice.models import PiiMapping as ServicePiiMapping
from wordsworth.object_store import InMemoryObjectStore

from cutover_copy_fixtures import fake_key_paths, seed_clean


def test_copy_all_carries_over_the_table_map(session_factory, keyservice_session_factory):
    objects = InMemoryObjectStore()
    key_paths = fake_key_paths()
    seed = seed_clean(session_factory, objects, key_paths)

    with session_factory() as wsession, keyservice_session_factory() as ssession:
        counts = copy_all(wsession, ssession)
        ssession.commit()

        assert counts == {"known_documents": 3, "key_vault": 2, "pii_mappings": 2,
                          "document_keys": 2, "document_tokens": 2}

        live = ssession.get(KnownDocument, seed["live_id"])
        assert live.domain == "acme"
        assert live.deleted_at is None

        deleted = ssession.get(KnownDocument, seed["deleted_id"])
        assert deleted.deleted_at is not None

        legacy = ssession.get(KnownDocument, seed["legacy_id"])
        assert legacy.domain == seed["legacy_domain"]
        assert legacy.deleted_at is None

        active_row = ssession.get(ServiceKeyVaultRecord, seed["active_key_id"])
        assert active_row.status == "active"
        retired_row = ssession.get(ServiceKeyVaultRecord, seed["retired_key_id"])
        assert retired_row.status == "retired"

        tokens = {t.token: t.source for t in ssession.execute(
            select(DocumentToken).where(DocumentToken.document_id == seed["live_id"])
        ).scalars()}
        assert tokens == {seed["minted_token"]: "copied_minted",
                          seed["backfilled_token"]: "copied_backfilled"}

        assert ssession.get(ServicePiiMapping, seed["minted_token"]) is not None
        assert ssession.get(ServicePiiMapping, seed["backfilled_token"]) is not None

        sealed_row = ssession.get(ServiceDocumentKeyRecord, seed["sealed_object_key"])
        assert sealed_row.sealed_at is not None
        unsealed_row = ssession.get(ServiceDocumentKeyRecord, seed["unsealed_object_key"])
        assert unsealed_row.sealed_at is None
