"""Versioned allow/deny lists that refine detection (add-detection-feedback).

The boring alternative to a rules engine: two JSON files in a git-versioned
directory, loaded at start, content-hashed into every de-identify audit record.

``allow.json``  {"PERSON": [{"patroon": "^Jansen BV$", "reden": "..."}]} — typed
patterns whose match is NOT PII of that type; a detection of that type whose
value fullmatches is dropped (never across types). **Elke regel draagt een
reden**: dit is de enige plek in dit systeem waar een wijziging stilletjes tot
mínder pseudonimisering leidt, en een kale lijst woorden is een lijst die
niemand kan nakijken. Een regel zonder reden wordt geweigerd bij het laden —
niet overgeslagen, geweigerd, want half een lijst toepassen is erger dan geen.
Een sleutel die met ``_`` begint is commentaar en wordt overgeslagen: JSON kent
geen commentaar, en een lijst die kan uitleggen waarom hij bestaat is meer waard
dan een lijst die dat niet kan.

``deny.json``   {"KENTEKEN": ["\\\\b[A-Z]{2}-\\\\d{3}-[A-Z]\\\\b", ...]} — typed
patterns that ARE PII; every match becomes a detection (layer ``list``, score
1.0) in addition to what the detectors found.

Feedback (``POST /documents/{id}/feedback``) is recorded in the audit trail;
changing these files stays a reviewed git change by a human. No auto-learning."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .openanonymiser_driver import Entity
from .public_names import PublicNames

LIST_LAYER = "list"


def _patronen(path: Path, type_: str, regels) -> list[re.Pattern[str]]:
    """De patronen van één type, en de eis dat elk een reden draagt.

    Twee vormen worden gelezen: een kale string (deny — daar voegt een regel PII
    tóé, en dat is de veilige kant op) en een object met `patroon` en `reden`.
    Voor `allow` is de kale vorm niet genoeg; zie de moduledocstring.
    """
    if not isinstance(regels, list):
        raise ValueError(f"{path}: {type_}: verwacht een lijst")
    uit = []
    for regel in regels:
        if isinstance(regel, str):
            if path.name == "allow.json":
                raise ValueError(
                    f"{path}: {type_}: regel {regel!r} heeft geen reden. Een "
                    "allow-regel haalt bescherming weg; zonder reden is hij "
                    "niet na te kijken.")
            uit.append(re.compile(regel))
            continue
        if not isinstance(regel, dict) or not regel.get("patroon"):
            raise ValueError(f"{path}: {type_}: verwacht {{patroon, reden}}")
        if not str(regel.get("reden") or "").strip():
            raise ValueError(
                f"{path}: {type_}: regel {regel['patroon']!r} heeft geen reden.")
        uit.append(re.compile(regel["patroon"]))
    return uit


@dataclass
class DetectionLists:
    allow: dict[str, list[re.Pattern[str]]] = field(default_factory=dict)
    deny: dict[str, list[re.Pattern[str]]] = field(default_factory=dict)
    hash: str | None = None  # sha256 over the files; None = no lists configured
    # public-names-are-not-pii: places and government bodies, from
    # `public-names.json` in the same directory, inside the same hash: a change
    # to what is public changes what every document holds, so `only_outdated`
    # and the redacted-PDF staleness check must see it.
    public: PublicNames = field(default_factory=PublicNames)

    @classmethod
    def load(cls, directory: str | Path | None) -> "DetectionLists":
        """Read ``allow.json``/``deny.json`` from ``directory``; missing dir or
        files = empty lists. A malformed file or pattern is a hard error."""
        if not directory:
            return cls()
        base = Path(directory)
        digest = hashlib.sha256()
        parsed: dict[str, dict[str, list[re.Pattern[str]]]] = {}
        for name in ("allow", "deny"):
            path = base / f"{name}.json"
            raw = path.read_bytes() if path.exists() else b"{}"
            digest.update(name.encode() + b"\0" + raw + b"\0")
            data = json.loads(raw or b"{}")
            if not isinstance(data, dict):
                raise ValueError(f"{path}: expected an object of TYPE -> [patterns]")
            # Een sleutel die met "_" begint is commentaar. JSON kent dat niet,
            # en een lijst die uitlegt waarom hij bestaat is meer waard dan een
            # lijst die dat niet kan.
            parsed[name] = {str(t).upper(): _patronen(path, t, pats)
                            for t, pats in data.items()
                            if not str(t).startswith("_")}
        public = PublicNames.load(base)
        if public:
            digest.update(b"public-names\0" + public.raw + b"\0")
        return cls(parsed["allow"], parsed["deny"], digest.hexdigest(), public)

    def apply(self, text: str, detections: list[Entity]
              ) -> tuple[list[Entity], dict[str, int]]:
        """`apply_detailed` with allow and public-name drops counted together."""
        kept, suppressed, public = self.apply_detailed(text, detections)
        for t, n in public.items():
            suppressed[t] = suppressed.get(t, 0) + n
        return kept, suppressed

    def apply_detailed(self, text: str, detections: list[Entity]
                       ) -> tuple[list[Entity], dict[str, int], dict[str, int]]:
        """(refined detections, suppressed count per type). Deny adds matches as
        ``list``-layer detections; allow then removes a same-type detection whose
        value fullmatches -- whichever layer found it. Pure.

        Allow runs LAST, over deny's matches too (urls-are-detected, 2026-09-23).
        Before, deny appended after the allow filter, so no exception could be
        written for a deny rule: a web-address rule would have taken the
        municipality's own site with it in every document. Allow still never
        crosses types.

        Public names go last (public-names-are-not-pii), over what is left, and
        are counted apart: (kept, suppressed by allow, dropped as public)."""
        candidates = list(detections)
        for t, pats in self.deny.items():
            for p in pats:
                for m in p.finditer(text):
                    candidates.append(
                        Entity(t, m.group(0), m.start(), m.end(), LIST_LAYER, 1.0))
        kept: list[Entity] = []
        suppressed: dict[str, int] = {}
        for e in candidates:
            t = e.entity_type.upper()
            if self._allowed(t, e.text):
                suppressed[t] = suppressed.get(t, 0) + 1
                continue
            kept.append(e)
        kept, public = self.public.filter(text, kept)
        return kept, suppressed, public

    def allowed_spans(self, text: str, type_: str) -> list[tuple[int, int]]:
        """Spans of the deny matches of ``type_`` that an allow rule of the same
        type exempts -- exactly the list-layer matches `apply` suppresses.

        allowed-host-stays-whole: the replacement step needs to know WHERE an
        exempted address stands, not just that one was exempted, so it can
        leave its host alone. Same test as `apply` (`_allowed`), so the two
        cannot drift apart."""
        t = type_.upper()
        return [m.span() for p in self.deny.get(t, ()) for m in p.finditer(text)
                if self._allowed(t, m.group(0))]

    def _allowed(self, type_: str, value: str) -> bool:
        return any(p.fullmatch(value) for p in self.allow.get(type_, ()))
