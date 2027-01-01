# SPDX-License-Identifier: MIT
"""Box map computation, wired into `process` and `reanonymize` (design.md).

The box map needs each redacted value's clear text to locate it in the PDF.
That value is never stored anywhere in the clear — the ONE place it still
exists after anonymisation is encrypted in `pii_mappings`, keyed by the same
pseudonym the reversible driver just minted. So this module decrypts each of
the document's registered pseudonyms, exactly as a reveal does, but only to
hand the value to `build_box_map` in the same call stack — the result it
persists (`BoxMap`) carries page, rect and token only, never the value
(the same contract `AnonymizationResult` already keeps).

Nothing here runs without BOTH a key provider and a mapping store: the
irreversible driver keeps no mapping, so there is no value to decrypt, and a
document processed under it simply never gets a box map (no silent partial
result — `GET .../redacted.pdf` then answers 409, not a guess).
"""
from __future__ import annotations

import hashlib
import json
from uuid import UUID

from sqlalchemy.orm import Session

from . import audit, pseudonym_registry
from .crypto import decrypt
from .keys import KeyProvider
from .mapping_store import MappingStore
from .models import BoxMap
from .pdf_boxes import Box, Rect, ValueNotLocatedError, build_box_map
from .pseudonymizer import label_of


def _clear_values(
    tokens: set[str], key_provider: KeyProvider, mapping_store: MappingStore,
) -> dict[str, str]:
    """token -> clear value, for every token this installation can still
    decrypt. A token whose mapping or key is gone is left out;
    `build_box_map` then refuses the document as not located."""
    values: dict[str, str] = {}
    for token in sorted(tokens):
        mapping = mapping_store.get(token)
        if mapping is None:
            continue
        try:
            key = key_provider.key(mapping.key_id)
        except KeyError:
            continue
        values[token] = decrypt(key.material, mapping.ciphertext, mapping.nonce)
    return values


def _serialise(boxes: list[Box]) -> list[dict]:
    return [{"page": b.page, "rect": [b.rect.x0, b.rect.y0, b.rect.x1, b.rect.y1],
            "token": b.token}
            for b in boxes]


def boxes_of(box_map: BoxMap) -> list[Box]:
    return [Box(row["page"], Rect(*row["rect"]), row["token"]) for row in box_map.boxes]


#: Why a document's redacted PDF cannot be served (`box_map_status`).
NO_BOX_MAP = "no-box-map"
STALE = "stale"


def current_lists_hash() -> str | None:
    """The hash of the detection lists as currently configured."""
    from .config import settings
    from .detection_lists import DetectionLists

    return DetectionLists.load(settings.detection_lists_dir).hash


def box_map_status(session: Session, document_id: UUID,
                   lists_hash: str | None) -> tuple[BoxMap | None, str | None]:
    """``(box_map, None)`` when the box map is present and current, else
    ``(box_map_or_None, NO_BOX_MAP | STALE)``. The one check behind both
    ``GET .../redacted.pdf`` and the console's link to it.

    Compared against the lists AS CURRENTLY CONFIGURED, not against the
    document's own audit trail: those two are the same number right after
    `reanonymize` runs, by construction, so comparing a document to itself
    could never detect staleness. Staleness is the lists having moved on
    git/deploy since the box map was made."""
    box_map = session.get(BoxMap, document_id)
    if box_map is None:
        return None, NO_BOX_MAP
    if box_map.lists_hash != lists_hash:
        return box_map, STALE
    return box_map, None


def redacted_prefix(document_id: UUID) -> str:
    """Every cached render of one document lives under this prefix; a deletion
    removes all of them (`deletion_renders`)."""
    return f"redacted/{document_id}/"


def redacted_cache_key(document_id: UUID, render_version: int, boxmap_hash: str) -> str:
    return f"{redacted_prefix(document_id)}{render_version}/{boxmap_hash}"


def compute_box_map(
    session: Session, document_id: UUID, pdf_bytes: bytes,
    anonymized_text: str, lists_hash: str | None,
    key_provider: KeyProvider, mapping_store: MappingStore,
) -> BoxMap | None:
    """Compute and persist the box map for one document, or — when a value
    cannot be located — write a `value-not-located` audit record and persist
    nothing (no partial box map, ever; the null-vector rule applied here).

    A refusal also removes the map an earlier run left. That map was made for
    the text before this one, so it covers nothing this run found new, and
    `box_map_status` would still call it current: it compares lists, not texts.

    Returns the persisted `BoxMap`, or `None` when a value could not be
    located (the caller's transaction commits the removal and the audit record
    together)."""
    tokens = pseudonym_registry.registered(session, document_id) & \
        pseudonym_registry.tokens_in(anonymized_text)
    values = _clear_values(tokens, key_provider, mapping_store)
    # Tokens inside a value: minted by the same run (`neutralise_foreign_tokens`
    # defuses any that were in the source), but not in the text themselves.
    inside = set().union(*map(pseudonym_registry.tokens_in, values.values()))
    inner = _clear_values(inside, key_provider, mapping_store)
    state = audit.current_state(session, document_id)
    try:
        boxes = build_box_map(pdf_bytes, anonymized_text, list(values.items()), inner)
    except ValueNotLocatedError as exc:
        earlier = session.get(BoxMap, document_id)
        if earlier is not None:
            session.delete(earlier)
            session.flush()
        audit.append(
            session, document_id=document_id,
            from_state=state.value, to_state=state.value,
            step="value-not-located",
            payload={"pii_type": label_of(exc.token),
                     "in_anonymized": exc.in_anonymized,
                     "in_positioned": exc.in_positioned},
        )
        return None
    payload = json.dumps(_serialise(boxes), sort_keys=True)
    boxmap_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    box_map = BoxMap(document_id=document_id, boxes=json.loads(payload),
                     lists_hash=lists_hash, boxmap_hash=boxmap_hash)
    session.merge(box_map)
    session.flush()
    return box_map
