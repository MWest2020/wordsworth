# SPDX-License-Identifier: MIT
"""Both key paths (design.md "Where it runs and what it reaches"), over each
side's own vault/originals stores. ``from_settings`` builds the real pair;
``from_fake`` is what tests inject (``FakeTransit``). Verification looks
keys up by ``key_id`` only (``DurableKeyProvider.key``) -- nothing here
calls ``current_key``, so a verification never mints."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from .document_keys import DocumentKeys as WordsworthDocumentKeys
from .keys import DurableKeyProvider
from .keyservice.config import settings as keyservice_settings
from .keyservice.doc_keys import DocumentKeys as ServiceDocumentKeys
from .keyservice.stores_pii import PostgresKeyVaultStore as ServiceKeyVaultStore
from .transit import PostgresKeyVaultStore as WordsworthKeyVaultStore
from .transit import Transit, transit_factory


@dataclass
class KeyPaths:
    wordsworth_mappings: DurableKeyProvider
    service_mappings: DurableKeyProvider
    wordsworth_originals: WordsworthDocumentKeys
    service_originals: ServiceDocumentKeys


def from_settings(wordsworth_session: Session, service_session: Session) -> KeyPaths:
    """The real pair: wordsworth's ``WORDSWORTH_OPENBAO_*``, the service's
    ``KEYSERVICE_OPENBAO_*``/``KEYSERVICE_TRANSIT_KEK`` (design.md's
    table)."""
    from .config import settings as wordsworth_settings

    wordsworth_transit_for = transit_factory(wordsworth_settings.openbao_url,
                                             wordsworth_settings.openbao_token)
    service_transit_for = transit_factory(keyservice_settings.openbao_url,
                                          keyservice_settings.openbao_token)
    return KeyPaths(
        wordsworth_mappings=DurableKeyProvider(
            WordsworthKeyVaultStore(wordsworth_session),
            wordsworth_transit_for(wordsworth_settings.transit_kek_name)),
        service_mappings=DurableKeyProvider(
            ServiceKeyVaultStore(service_session),
            service_transit_for(keyservice_settings.transit_kek)),
        wordsworth_originals=WordsworthDocumentKeys(wordsworth_transit_for),
        service_originals=ServiceDocumentKeys(service_transit_for),
    )


def from_fake(wordsworth_session: Session, service_session: Session, *,
             wordsworth_transit: Transit, service_transit: Transit) -> KeyPaths:
    """Tests inject their own ``Transit`` (``FakeTransit``) for both sides,
    one KEK name each -- enough for the fakes, which do not distinguish KEK
    names."""
    return KeyPaths(
        wordsworth_mappings=DurableKeyProvider(
            WordsworthKeyVaultStore(wordsworth_session), wordsworth_transit),
        service_mappings=DurableKeyProvider(
            ServiceKeyVaultStore(service_session), service_transit),
        wordsworth_originals=WordsworthDocumentKeys(lambda _kek: wordsworth_transit),
        service_originals=ServiceDocumentKeys(lambda _kek: service_transit),
    )
