# SPDX-License-Identifier: MIT
"""The seam both kinds of key-authority driver share (design.md "The
interface"): `KeyOperations`, with exactly the three operations wordsworth
asks of a key authority. Not `KeyProvider`/`MappingStore` -- those hand key
material and ciphertext to the caller, which a service driver must never do
(design.md "The shared interface is operations, not KeyProvider /
MappingStore")."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy.orm import Session

#: The fixed list `open_original`'s `purpose` is drawn from -- the same
#: frozenset as `wordsworth.keyservice.api_open.PURPOSES`, defined again here
#: rather than imported (design.md "The interface": importing the service's
#: route module would load the service's settings into wordsworth).
OPEN_PURPOSES = frozenset({
    "process", "reanonymize", "ocr_recovery", "redacted_pdf", "reveal_pdf",
    "seal_verify",
})


@dataclass(frozen=True)
class Item:
    type: str
    value: str


@dataclass(frozen=True)
class DeletionResult:
    """The four fields of the service's `DocumentDeletionResponse`
    (`keyservice/api_documents.py`)."""

    keys: int       # data keys destroyed
    tokens: int     # registry rows removed for the document
    mappings: int   # mapping rows removed (no other document linked)
    grants: int     # grants scoped to the document removed


@runtime_checkable
class KeyOperations(Protocol):
    def pseudonymise(self, document_id: UUID, domain: str,
                     items: Sequence[Item]) -> list[str]: ...
    def open_original(self, document_id: UUID, object_key: str,
                      purpose: str) -> bytes: ...
    def delete_document(self, document_id: UUID) -> DeletionResult: ...


#: `factory(session) -> KeyOperations`, the shape `serve.py` already uses for
#: `anonymizer_factory` and `grant_store_factory` (design.md "Transaction
#: contract").
KeyOperationsFactory = Callable[[Session], "KeyOperations"]


class KeyOperationError(Exception):
    """Base of every refusal a `KeyOperations` driver raises. Messages carry
    ids and statuses only, never a value, a token or a key (design.md
    "Refusals")."""


class InvalidPurpose(KeyOperationError):
    """`open_original`'s purpose is not in `OPEN_PURPOSES`. Raised before
    either driver reads or sends anything."""


class UnknownObject(KeyOperationError):
    """`open_original`'s object key has no key row, or the row belongs to
    another document."""


class DoesNotOpen(KeyOperationError):
    """The sealed envelope or its header does not open: a tampered object, or
    unsealed bytes under a key row."""


class DomainConflict(KeyOperationError):
    """`pseudonymise`'s document is already known under another domain
    (service only: the in-process driver's callers already run on a live
    document whose domain they registered)."""


class DocumentDeleted(KeyOperationError):
    """`pseudonymise`'s document is tombstoned (service only)."""


class RateLimited(KeyOperationError):
    """`open_original` exceeded the service's per-caller rate limit (service
    only; the in-process driver has no counterpart)."""

    def __init__(self, retry_after: int):
        super().__init__(f"rate limited; retry after {retry_after}s")
        self.retry_after = retry_after


class KeyServiceUnavailable(KeyOperationError):
    """The key provider, Transit, or the service itself could not be
    reached -- never distinguishes this from a key that genuinely does not
    unwrap (design.md "What the contract does not compare", point 7)."""


class KeyServiceRefused(KeyOperationError):
    """Any other non-2xx response from the service (401, 413, 422, …)."""

    def __init__(self, status: int):
        super().__init__(f"key service refused: {status}")
        self.status = status
