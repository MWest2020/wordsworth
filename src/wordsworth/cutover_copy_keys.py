# SPDX-License-Identifier: MIT
"""Both key paths the copy and its verification read through (design.md
"Where it runs and what it reaches"): wordsworth's own vault/originals keys,
and the service's, from each side's own OpenBao settings. A `KeyPaths` is
built once per run and passed down; tests build their own with `FakeTransit`
instead of `from_settings()`, which is the only function that touches real
settings."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from sqlalchemy.orm import Session

from .config import settings as wordsworth_settings
from .document_keys import DocumentKeys
from .keys import DurableKeyProvider
from .keyservice import doc_keys as service_doc_keys
from .keyservice import stores_pii
from .keyservice.config import settings as service_settings
from .keyservice.db import check_openbao_refuse_to_start
from .transit import OpenBaoTransit, PostgresKeyVaultStore, Transit, transit_factory


@dataclass
class KeyPaths:
    """Both sides' key paths for one run. The mapping providers take a
    session because `DurableKeyProvider` is built over a vault store bound
    to one; the originals stores hold no session (design.md "Modules")."""

    wordsworth_transit: Transit
    service_transit: Transit
    wordsworth_transit_for: Callable[[str], Transit]
    service_transit_for: Callable[[str], Transit]

    def wordsworth_mapping_keys(self, session: Session) -> DurableKeyProvider:
        return DurableKeyProvider(PostgresKeyVaultStore(session), self.wordsworth_transit)

    def service_mapping_keys(self, session: Session) -> DurableKeyProvider:
        return DurableKeyProvider(stores_pii.PostgresKeyVaultStore(session), self.service_transit)

    def wordsworth_originals_keys(self) -> DocumentKeys:
        return DocumentKeys(self.wordsworth_transit_for)

    def service_originals_keys(self) -> service_doc_keys.DocumentKeys:
        return service_doc_keys.DocumentKeys(self.service_transit_for)


def from_settings() -> KeyPaths:
    """The real key paths, built from each side's own OpenBao settings.
    Refuses first (``check_openbao_refuse_to_start``) on the service's
    settings -- the same rule the service itself enforces at startup -- so a
    missing `KEYSERVICE_OPENBAO_*` setting is named, never its value."""
    check_openbao_refuse_to_start(service_settings.openbao_url, service_settings.openbao_token)
    return KeyPaths(
        wordsworth_transit=OpenBaoTransit(
            wordsworth_settings.openbao_url, wordsworth_settings.openbao_token,
            wordsworth_settings.transit_kek_name),
        service_transit=OpenBaoTransit(
            service_settings.openbao_url, service_settings.openbao_token,
            service_settings.transit_kek),
        wordsworth_transit_for=transit_factory(
            wordsworth_settings.openbao_url, wordsworth_settings.openbao_token),
        service_transit_for=transit_factory(
            service_settings.openbao_url, service_settings.openbao_token),
    )
