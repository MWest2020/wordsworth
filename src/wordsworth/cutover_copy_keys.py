# SPDX-License-Identifier: MIT
"""The two key paths the copy and its verification read through (design.md
"Where it runs and what it reaches"): one `Transit` factory and one KEK
name per side for the mapping-key path (`key_vault`/`pii_mappings`), and
one `DocumentKeys` per side for the originals-key path (`document_keys`).
Tests inject their own `transit_for`/objects (`FakeTransit`,
`InMemoryObjectStore`) instead of reading settings.

Before anything is built, the service's own refuse-to-start checks run on
its settings (`keyservice.db.check_refuse_to_start`,
`check_openbao_refuse_to_start`) -- so pointing the service side at
wordsworth's own database is refused by the same rules the service uses,
and a missing setting exits 2 naming the variable, never its value."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from sqlalchemy.orm import Session, sessionmaker

from . import db as wordsworth_db
from .config import settings as wordsworth_settings
from .document_keys import DocumentKeys as WordsworthDocumentKeys
from .keys import DurableKeyProvider
from .object_store import ObjectStore
from .transit import PostgresKeyVaultStore as WordsworthVaultStore
from .transit import Transit, transit_factory

from .keyservice import db as keyservice_db
from .keyservice.config import settings as keyservice_settings
from .keyservice.doc_keys import DocumentKeys as ServiceDocumentKeys
from .keyservice.stores_pii import PostgresKeyVaultStore as ServiceVaultStore


@dataclass
class Sides:
    """Everything the copy and its verification need on both sides, built
    once per run (design.md "Where it runs and what it reaches")."""

    wordsworth_sessions: sessionmaker
    service_sessions: sessionmaker
    wordsworth_transit_for: Callable[[str], Transit]
    service_transit_for: Callable[[str], Transit]
    wordsworth_vault_kek: str
    service_vault_kek: str
    wordsworth_doc_keys: WordsworthDocumentKeys
    service_doc_keys: ServiceDocumentKeys
    wordsworth_objects: ObjectStore


def build_sides(*, wordsworth_objects: ObjectStore | None = None,
                wordsworth_transit_for: Callable[[str], Transit] | None = None,
                service_transit_for: Callable[[str], Transit] | None = None) -> Sides:
    """The real `Sides`, from settings -- or a test's own overrides for any
    of the three. Raises `keyservice.db.RefuseToStart` before opening
    anything when the service's database setting is missing, names
    wordsworth's own database, or (without an injected
    `service_transit_for`) its OpenBao settings are missing."""
    keyservice_db.check_refuse_to_start(keyservice_settings.database_url)
    if service_transit_for is None:
        keyservice_db.check_openbao_refuse_to_start(
            keyservice_settings.openbao_url, keyservice_settings.openbao_token)
        service_transit_for = transit_factory(
            keyservice_settings.openbao_url, keyservice_settings.openbao_token)
    if wordsworth_transit_for is None:
        wordsworth_transit_for = transit_factory(
            wordsworth_settings.openbao_url, wordsworth_settings.openbao_token)
    if wordsworth_objects is None:
        from .object_store_s3 import S3ObjectStore

        wordsworth_objects = S3ObjectStore.from_config()

    wordsworth_sessions = wordsworth_db.make_session_factory(wordsworth_db.make_engine())
    service_sessions = keyservice_db.make_session_factory(keyservice_db.make_engine())

    return Sides(
        wordsworth_sessions=wordsworth_sessions,
        service_sessions=service_sessions,
        wordsworth_transit_for=wordsworth_transit_for,
        service_transit_for=service_transit_for,
        wordsworth_vault_kek=wordsworth_settings.transit_kek_name,
        service_vault_kek=keyservice_settings.transit_kek,
        wordsworth_doc_keys=WordsworthDocumentKeys(wordsworth_transit_for),
        service_doc_keys=ServiceDocumentKeys(service_transit_for),
        wordsworth_objects=wordsworth_objects,
    )


def wordsworth_key_provider(sides: Sides, session: Session) -> DurableKeyProvider:
    """The mapping-key path on wordsworth's side, bound to this session.
    `.key(key_id)` only -- never `.current_key()`, so verification never
    mints (design.md check 3)."""
    return DurableKeyProvider(WordsworthVaultStore(session),
                              sides.wordsworth_transit_for(sides.wordsworth_vault_kek))


def service_key_provider(sides: Sides, session: Session) -> DurableKeyProvider:
    """The mapping-key path on the service's side, bound to this session."""
    return DurableKeyProvider(ServiceVaultStore(session),
                              sides.service_transit_for(sides.service_vault_kek))
