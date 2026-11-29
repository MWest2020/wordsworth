# SPDX-License-Identifier: MIT
"""design.md "Refusals": the service-only refusals, on the service driver
alone -- `DomainConflict`, `DocumentDeleted`, `RateLimited`,
`KeyServiceRefused` and `KeyServiceUnavailable` never happen in-process
(design.md "What the contract does not compare", points 3 and 4)."""
from __future__ import annotations

import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from key_operations_fixtures import new_document, service_app, service_factory
from wordsworth.key_operations import (DocumentDeleted, DomainConflict,
                                       KeyServiceRefused, KeyServiceUnavailable,
                                       RateLimited)
from wordsworth.key_operations_service import ServiceKeyOperations


def test_domain_conflict_raises_domain_conflict(
        session_factory, keyservice_database_url, keyservice_session_factory):
    factory, _client, _objects = service_factory(
        keyservice_database_url, keyservice_session_factory)
    document_id = new_document(session_factory)
    with session_factory() as session:
        ops = factory(session)
        ops.pseudonymise(document_id, "acme", [])
        with pytest.raises(DomainConflict):
            ops.pseudonymise(document_id, "other", [])


def test_deleted_document_raises_document_deleted(
        session_factory, keyservice_database_url, keyservice_session_factory):
    factory, _client, _objects = service_factory(
        keyservice_database_url, keyservice_session_factory)
    document_id = new_document(session_factory)
    with session_factory() as session:
        ops = factory(session)
        ops.pseudonymise(document_id, "acme", [])
        ops.delete_document(document_id)
        with pytest.raises(DocumentDeleted):
            ops.pseudonymise(document_id, "acme", [])


def test_rate_limited_raises_rate_limited_with_retry_after(
        session_factory, keyservice_database_url, keyservice_session_factory, monkeypatch):
    monkeypatch.setenv("KEYSERVICE_OPEN_BURST", "1")
    factory, client, objects = service_factory(
        keyservice_database_url, keyservice_session_factory)
    document_id = new_document(session_factory)
    resp = client.post(
        f"/v1/originals/{document_id}/seal",
        params={"domain": "acme", "object_key": "documents/a"}, content=b"plaintext")
    assert resp.status_code == 200
    objects.put("documents/a", resp.content)

    with session_factory() as session:
        ops = factory(session)
        ops.open_original(document_id, "documents/a", "process")  # spends the one token
        with pytest.raises(RateLimited) as exc:
            ops.open_original(document_id, "documents/a", "process")
    assert exc.value.retry_after >= 1


def test_wrong_token_raises_key_service_refused(
        session_factory, keyservice_database_url, keyservice_session_factory):
    app = service_app(keyservice_database_url, keyservice_session_factory)
    bad_client = TestClient(app, headers={"Authorization": "Bearer WRONG"})
    document_id = new_document(session_factory)
    ops = ServiceKeyOperations(bad_client, objects=None)
    with pytest.raises(KeyServiceRefused) as exc:
        ops.pseudonymise(document_id, "acme", [])
    assert exc.value.status == 401


class _BrokenTransport(httpx.BaseTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("key service unreachable")


def test_transport_error_raises_key_service_unavailable():
    client = httpx.Client(transport=_BrokenTransport(), base_url="http://keyservice.invalid")
    ops = ServiceKeyOperations(client, objects=None)
    with pytest.raises(KeyServiceUnavailable):
        ops.pseudonymise(uuid.uuid4(), "acme", [])
