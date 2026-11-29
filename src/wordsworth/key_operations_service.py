# SPDX-License-Identifier: MIT
"""`KeyOperations` over the key service's `/v1` routes (design.md "The
service driver"). Synchronous -- every caller is -- and ignores the session
the factory passes: the service commits on its own side before it answers.
No retries: `pseudonymise` is idempotent but every `open` counts against the
caller's rate limit, so whether and how to retry is decided per operation by
the switch."""
from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

import httpx

from .key_operations import (DeletionResult, DocumentDeleted, DoesNotOpen,
                             DomainConflict, InvalidPurpose, Item,
                             KeyServiceRefused, KeyServiceUnavailable,
                             OPEN_PURPOSES, RateLimited, UnknownObject)
from .object_store import ObjectStore


class ServiceKeyOperations:
    """Its public methods are exactly the three operations: no method,
    property or return value carries key material or ciphertext."""

    def __init__(self, client: httpx.Client, objects: ObjectStore):
        self._client = client
        self._objects = objects

    def pseudonymise(self, document_id: UUID, domain: str,
                     items: Sequence[Item]) -> list[str]:
        resp = self._post("/v1/pseudonymise", json={
            "document_id": str(document_id), "domain": domain,
            "items": [{"type": item.type, "value": item.value} for item in items]})
        if resp.status_code == 409:
            raise DomainConflict(str(document_id))
        if resp.status_code == 410:
            raise DocumentDeleted(str(document_id))
        self._raise_for_other_refusal(resp)
        return resp.json()["tokens"]

    def open_original(self, document_id: UUID, object_key: str,
                      purpose: str) -> bytes:
        if purpose not in OPEN_PURPOSES:
            raise InvalidPurpose(f"purpose not allowed: {purpose!r}")
        # ObjectMissingError propagates unchanged; nothing is sent for it.
        sealed = self._objects.get_raw(object_key)
        resp = self._post(
            f"/v1/originals/{document_id}/open",
            params={"object_key": object_key, "purpose": purpose},
            content=sealed)
        if resp.status_code == 404:
            raise UnknownObject(f"no key for object {object_key!r}")
        if resp.status_code == 409:
            raise DoesNotOpen("sealed object does not open")
        if resp.status_code == 429:
            raise RateLimited(int(resp.headers.get("Retry-After", "1")))
        self._raise_for_other_refusal(resp)
        return resp.content

    def delete_document(self, document_id: UUID) -> DeletionResult:
        try:
            resp = self._client.delete(f"/v1/documents/{document_id}")
        except httpx.TransportError as exc:
            raise KeyServiceUnavailable("key service unreachable") from exc
        self._raise_for_other_refusal(resp)
        return DeletionResult(**resp.json())

    def _post(self, path: str, **kwargs) -> httpx.Response:
        try:
            return self._client.post(path, **kwargs)
        except httpx.TransportError as exc:
            raise KeyServiceUnavailable("key service unreachable") from exc

    @staticmethod
    def _raise_for_other_refusal(resp: httpx.Response) -> None:
        if resp.status_code == 503:
            raise KeyServiceUnavailable("key service unavailable")
        if resp.status_code // 100 != 2:
            raise KeyServiceRefused(resp.status_code)
