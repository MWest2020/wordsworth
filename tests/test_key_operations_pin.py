# SPDX-License-Identifier: MIT
"""design.md "The pin": a token is the same through either driver only
while the key vault is the same (same key ids, material, scopes). Proves
the service's token derivation agrees with wordsworth's own, rather than a
second implementation that must be kept in sync by hand. Neither test
asserts a token as a literal."""
from __future__ import annotations

from datetime import datetime, timezone

from key_operations_fixtures import inprocess_factory, new_document, service_factory
from wordsworth.key_operations import Item
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.models import KeyVaultRecord
from wordsworth.transit import FakeTransit

_ITEM = Item("PERSON", "Jan Jansen")


def _copy_key_vault(session_factory, keyservice_session_factory):
    with session_factory() as session:
        rows = [(r.key_id, r.scope, r.wrapped_material, r.status)
               for r in session.query(KeyVaultRecord).all()]
    with keyservice_session_factory() as ks_session:
        for key_id, scope, wrapped_material, status in rows:
            if ks_session.get(ServiceKeyVaultRecord, key_id) is None:
                ks_session.add(ServiceKeyVaultRecord(
                    key_id=key_id, scope=scope, wrapped_material=wrapped_material,
                    status=status, created_at=datetime.now(timezone.utc)))
        ks_session.commit()


def test_equal_tokens_only_while_the_vault_is_the_same(
        session_factory, keyservice_database_url, keyservice_session_factory):
    inprocess, _originals = inprocess_factory(session_factory)
    service, _client, _objects = service_factory(
        keyservice_database_url, keyservice_session_factory)

    document_id = new_document(session_factory)
    with session_factory() as session:
        inprocess_token = inprocess(session).pseudonymise(document_id, "acme", [_ITEM])[0]
        session.rollback()  # the vault row the key provider wrote is its own commit

    _copy_key_vault(session_factory, keyservice_session_factory)

    with session_factory() as session:
        service_token = service(session).pseudonymise(document_id, "acme", [_ITEM])[0]
    assert service_token == inprocess_token

    with keyservice_session_factory() as ks_session:
        row = ks_session.query(ServiceKeyVaultRecord).filter_by(scope="acme/PERSON").one()
        row.wrapped_material = FakeTransit().wrap(b"x" * 32)  # a different, validly wrapped key
        ks_session.commit()

    with session_factory() as session:
        changed_token = service(session).pseudonymise(document_id, "acme", [_ITEM])[0]
    assert changed_token != service_token
