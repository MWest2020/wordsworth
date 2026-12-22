# SPDX-License-Identifier: MIT
"""Both key paths (design.md "Where it runs and what it reaches"): the
wordsworth-side and the service-side key provider and document-key store,
built from each side's own settings. Injectable for tests, which pass their
own ``transit_for`` factories (``FakeTransit``) instead of reading OpenBao
settings.

Verification looks keys up by ``key_id`` only -- ``KeyProvider.key``, never
``current_key`` -- so running a verification never mints."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from sqlalchemy.orm import Session

from . import config as wordsworth_config
from .document_keys import DocumentKeys as WordsworthDocumentKeys
from .keys import DurableKeyProvider, KeyProvider
from .keyservice import config as keyservice_config
from .keyservice import doc_keys as keyservice_doc_keys
from .keyservice.stores_pii import PostgresKeyVaultStore as ServiceKeyVaultStore
from .transit import PostgresKeyVaultStore as WordsworthKeyVaultStore
from .transit import Transit, transit_factory


@dataclass(frozen=True)
class KeyPaths:
    """Bound to no session: a caller builds a provider per transaction, the
    same convention as ``DurableKeyProvider``/``OriginalsStore`` elsewhere."""

    wordsworth_transit_for: Callable[[str], Transit]
    service_transit_for: Callable[[str], Transit]

    def wordsworth_keys(self, session: Session) -> KeyProvider:
        return DurableKeyProvider(
            WordsworthKeyVaultStore(session),
            self.wordsworth_transit_for(wordsworth_config.settings.transit_kek_name))

    def service_keys(self, session: Session) -> KeyProvider:
        return DurableKeyProvider(
            ServiceKeyVaultStore(session),
            self.service_transit_for(keyservice_config.settings.transit_kek))

    def wordsworth_document_keys(self) -> WordsworthDocumentKeys:
        return WordsworthDocumentKeys(self.wordsworth_transit_for)

    def service_document_keys(self) -> keyservice_doc_keys.DocumentKeys:
        return keyservice_doc_keys.DocumentKeys(self.service_transit_for)


def build_key_paths(*, wordsworth_transit_for: Callable[[str], Transit] | None = None,
                    service_transit_for: Callable[[str], Transit] | None = None) -> KeyPaths:
    """From each side's OpenBao settings, unless a caller (a test) supplies
    its own factory for one or both sides."""
    if wordsworth_transit_for is None:
        wordsworth_transit_for = transit_factory(
            wordsworth_config.settings.openbao_url, wordsworth_config.settings.openbao_token)
    if service_transit_for is None:
        service_transit_for = transit_factory(
            keyservice_config.settings.openbao_url, keyservice_config.settings.openbao_token)
    return KeyPaths(wordsworth_transit_for, service_transit_for)
