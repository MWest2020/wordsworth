# SPDX-License-Identifier: MIT
"""`KeyOperations` over today's in-process stack (design.md "The in-process
driver"): `Pseudonymizer`, `DurableKeyProvider`, `PostgresMappingStore`,
`OriginalsStore` and the deletion helpers. Part of the caller's transaction
-- nothing here commits (design.md "Transaction contract").
`deletion.delete_document` itself is not changed; the switch rewires it to
this interface."""
from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from cryptography.exceptions import InvalidTag
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import deletion_keys, deletion_mappings
from .deletion_renders import DeletionCounts
from .document_keys import DocumentKeyRecord, OriginalsKeyUnavailable
from .key_operations import (DeletionResult, DoesNotOpen, InvalidPurpose, Item,
                             KeyServiceUnavailable, OPEN_PURPOSES, UnknownObject)
from .keys import KeyProvider
from .models import Document, GrantRecord
from .originals_envelope import open as envelope_open
from .originals_store import OriginalsStore
from .pseudonymizer import Pseudonymizer


class InProcessKeyOperations:
    """`session` is the caller's; `key_provider` is the `KeyProvider`
    `serve.py` already builds in reversible mode, and `originals` is an
    `OriginalsStore` (its `.objects` and `.keys` are public)."""

    def __init__(self, session: Session, key_provider: KeyProvider,
                originals: OriginalsStore):
        self._session = session
        self._keys = key_provider
        self._originals = originals

    def pseudonymise(self, document_id: UUID, domain: str,
                     items: Sequence[Item]) -> list[str]:
        from .mapping_store import PostgresMappingStore

        pseudonymizer = Pseudonymizer(
            self._keys, PostgresMappingStore(self._session), domain=domain)
        try:
            return [pseudonymizer.pseudonym(item.type, item.value) for item in items]
        except Exception as exc:
            raise KeyServiceUnavailable("key provider unavailable") from exc

    def open_original(self, document_id: UUID, object_key: str,
                      purpose: str) -> bytes:
        if purpose not in OPEN_PURPOSES:
            raise InvalidPurpose(f"purpose not allowed: {purpose!r}")
        # ObjectMissingError propagates unchanged, same as the service route.
        stored = self._originals.objects.get_raw(object_key)
        row = self._session.get(DocumentKeyRecord, object_key)
        if row is None or row.document_id != document_id:
            raise UnknownObject(f"no key for object {object_key!r}")
        try:
            key = self._originals.keys.unwrap(self._session, object_key)
        except OriginalsKeyUnavailable as exc:
            raise KeyServiceUnavailable("key unavailable") from exc
        try:
            return envelope_open(key.material, key.key_id, object_key, stored)
        except (InvalidTag, ValueError) as exc:
            raise DoesNotOpen("sealed object does not open") from exc

    def delete_document(self, document_id: UUID) -> DeletionResult:
        if self._session.get(Document, document_id) is None:
            return DeletionResult(0, 0, 0, 0)

        _, doomed = deletion_keys.doomed(self._session, document_id, lock=True)

        grant_rows = self._session.execute(
            select(GrantRecord).where(GrantRecord.document_id == document_id)
        ).scalars().all()
        for row in grant_rows:
            self._session.delete(row)

        counts = DeletionCounts()
        deletion_mappings.remove(self._session, document_id, counts, dry_run=False)

        self._session.flush()
        deletion_keys.destroy(self._session, doomed)
        self._originals.keys.evict(doomed)

        return DeletionResult(keys=len(doomed), tokens=counts.pseudonyms,
                              mappings=counts.mappings, grants=len(grant_rows))
