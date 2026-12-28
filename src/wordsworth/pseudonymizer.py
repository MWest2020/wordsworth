"""Reversible de-identification: stable keyed pseudonyms + a separated encrypted
mapping. `Pseudonymizer` satisfies the `Anonymizer` protocol, so it drops into
the pipeline's de-identify step as an alternative driver.

Deanonymization is an audited access event: it appends a `deanonymize` record to
the append-only, hash-chained audit trail, logging the pseudonyms and actor —
never the recovered clear values."""
from __future__ import annotations

import hashlib
import hmac
import re
from typing import Callable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, detectors
from . import particle_names
from . import person_spans
from . import pseudonym_registry
from .anonymizer import AnonymizationResult
from .config import settings
from .crypto import decrypt, encrypt
from .detection_lists import DetectionLists
from .public_names import LAYER as PUBLIC_LAYER
from .detection_stats import DETERMINISTIC, DetectionStats
from .keys import DEFAULT_DOMAIN, KeyProvider, scope_for
from .mapping_store import MappingStore
from .normalization import PROFILE_VERSION, normalize
from .pii_categories import category_of
from .models import AuditRecord
from .openanonymiser_driver import (
    AnonymizationEngineError,
    AnonymizationInvariantError,
    Entity,
    detect_entities,
)

# A detection seam: text -> entity spans. The default calls OpenAnonymiser; tests
# inject a fake so the reversible entity path is provable without the service.
DetectFn = Callable[[str], list[Entity]]

# Token labels are upper-cased PII types; allow digits/underscore so multi-word
# GLiNER types (e.g. PHONE_NUMBER) are matched and thus revealable.
_PSEUDONYM_RE = re.compile(r"\[[A-Z0-9_]+:[0-9a-f]{8}\]")

# Minimum length of a GLiNER entity value we will pseudonymise. Shorter spans are
# OCR/model noise (e.g. "ik", "re"), not PII; see _pseudonymize_entities.
_MIN_ENTITY_LEN = 3


def _token(key_material: bytes, label: str, value: str) -> str:
    # HMAC over the NORMALISED value so spelling/format variants of one
    # identifier collide onto one token (add-value-normalisation). The stored
    # ciphertext keeps the original spelling; only the derivation is canonical.
    msg = f"{label}:{normalize(label, value)}".encode("utf-8")
    return hmac.new(key_material, msg, hashlib.sha256).hexdigest()[:8]


def label_of(pseudonym: str) -> str:
    """The PII type carried in a ``[LABEL:hash]`` token, e.g. ``PERSON``.

    Publiek, want drie andere modules deden dit met de hand
    (`token[1:].split(":")[0].upper()`) naast deze functie die er al was. Vier
    kopieën van dezelfde aanname over tokenvorm: verandert die vorm ooit, dan
    vindt niemand ze alle vier.
    """
    return pseudonym[1:pseudonym.index(":")].upper()


#: Oude naam, nog in gebruik binnen deze module.
_label_of = label_of


def without_tokens(text: str, replacement: str = " ") -> str:
    """De tekst zonder de pseudonym-tokens erin.

    Voor alles dat woorden uit een document haalt en ze ergens anders neerzet —
    een onderwerpnaam, een facet, een samenvatting. Een token dat via zo'n weg
    op een scherm of in een URL belandt, is een lek naar plekken waar de
    reveal-gate nooit kijkt.

    Hier en niet bij de aanroeper, om dezelfde reden als `label_of`: de aanname
    over tokenvorm hoort op één plek te staan.

    `replacement` is standaard een spatie, want de meeste aanroepers knippen de
    tekst daarna toch in woorden. Wie de tekst laat lézen geeft beter een
    zichtbaar teken mee: een weggehaald token laat anders een gat achter dat als
    een taalfout leest in plaats van als een weglating.
    """
    return _PSEUDONYM_RE.sub(replacement, text)



def neutralise_foreign_tokens(text: str) -> tuple[str, int]:
    """Maak tokens die AL in de aangeleverde tekst staan onschadelijk.

    Een pseudonym als ``[PERSON:5c93c3df]`` is de sleutel waarmee ``_reveal`` de
    klare waarde uit de mapping-store haalt, en die store is globaal (opzoeken op
    pseudonym, niet per document — dat is bewust: dezelfde waarde krijgt overal
    hetzelfde token). Zonder deze stap kan iemand tokens oogsten uit een document
    dat hij mag inzien, ze letterlijk in zijn eigen document zetten, een grant
    vragen die netjes op dat eigen document gescoped is, en zo waarden onthullen
    die bij een ander document horen. De documentscope van een grant is dan
    betekenisloos (security-review 2026-09-06, CRITICAL).

    We weigeren zo'n document niet — een ingest die klapt op een vierkante haak is
    een makkelijke stoorzender — maar halen de vorm uit elkaar zodat hij nooit meer
    als token wordt herkend: ``[PERSON:5c93c3df]`` wordt ``(PERSON:5c93c3df)``. De
    inhoud blijft leesbaar, de betekenis als sleutel is weg.
    """
    count = 0

    def repl(m: "re.Match[str]") -> str:
        nonlocal count
        count += 1
        return "(" + m.group(0)[1:-1] + ")"

    return _PSEUDONYM_RE.sub(repl, text), count


def _reveal(
    text: str,
    allowed_types: set[str] | None,
    get_mapping,
    get_key,
    registered: set[str] | None = None,
) -> tuple[str, list[str]]:
    """Pure reveal substitution (no DB, no audit). Replace each token with its
    original only when it belongs to this document, its type is allowed AND its
    key resolves; otherwise leave the token untouched. Three independent gates.
    Returns (restored text, revealed tokens).

    ``registered`` is the set of pseudonyms belonging to the document being
    revealed. ``None`` means "do not check" and exists only for callers that have
    no document (the pure tests); the pipeline always passes a set.

    A refused token is left in place silently. Saying which tokens were refused
    would answer the question "does this value exist elsewhere in the corpus",
    and that answer is itself an oracle.
    """
    revealed: list[str] = []

    def repl(match: re.Match[str]) -> str:
        pseudonym = match.group(0)
        if registered is not None and pseudonym not in registered:
            return pseudonym  # not this document's token
        if allowed_types is not None and _label_of(pseudonym) not in allowed_types:
            return pseudonym  # type not granted
        mapping = get_mapping(pseudonym)
        if mapping is None:
            return pseudonym
        try:
            # By the mapping's stored key_id, so entries under any version
            # (pre-/post-rotation) decrypt; a KeyError means the caller lacks
            # this type's key, so the token stays pseudonymised.
            key = get_key(mapping.key_id)
        except KeyError:
            return pseudonym
        revealed.append(pseudonym)
        return decrypt(key.material, mapping.ciphertext, mapping.nonce)

    return _PSEUDONYM_RE.sub(repl, text), revealed


class Pseudonymizer:
    def __init__(self, key_provider: KeyProvider, mapping_store: MappingStore,
                 domain: str = DEFAULT_DOMAIN):
        self._keys = key_provider
        self._store = mapping_store
        self._domain = domain  # add-domain-keys: keys are scoped domain/TYPE

    def pseudonym(self, label: str, value: str) -> str:
        """The keyed ``[LABEL:hash8]`` token for one value of one PII type, with
        its encrypted original stored (idempotent). The ONE derivation shared by
        free text and datasets (add-dataset-pseudonymisation): same domain, same
        type, same normalised value → same token, whichever path produced it."""
        label = label.lower()
        # Each PII type is keyed under its own scope, so possessing a type's
        # key reveals only that type.
        key = self._keys.current_key(scope=scope_for(self._domain, label.upper()))
        pseudonym = f"[{label.upper()}:{_token(key.material, label, value)}]"
        ciphertext, nonce = encrypt(key.material, value)
        self._store.put(pseudonym, ciphertext, nonce, key.id, norm_version=PROFILE_VERSION)
        return pseudonym

    def anonymize(self, text: str) -> AnonymizationResult:
        # Eerst tokens onschadelijk maken die al in de brontekst staan: anders is
        # een geïnjecteerd token straks een sleutel naar andermans klare waarde.
        text, foreign = neutralise_foreign_tokens(text)
        counts: dict[str, int] = {}
        stats = DetectionStats(settings.detection_min_score)
        for label, pattern, validate, context in detectors.DETECTORS:
            text, counts[label] = detectors.substitute(
                text, pattern, lambda v, label=label: self.pseudonym(label, v),
                validate, context)
            stats.add(DETERMINISTIC, label, 1.0, counts[label])  # validated = certain
        if foreign:
            counts["FOREIGN_TOKEN_NEUTRALISED"] = foreign
        return AnonymizationResult(text=text, counts=counts, detections=stats.to_dict())


class ReversibleAnonymizer:
    """`Anonymizer` driver that makes ALL PII reversible keyed pseudonyms: the
    deterministic detectors (BSN/IBAN/email) via `Pseudonymizer`, then GLiNER
    entities (PERSON, LOCATION, …) via a detection seam. Every value becomes a
    `[TYPE:hash]` token under that type's key, with the encrypted original in the
    mapping store — so the index holds only pseudonyms and any type is revealable
    by whoever holds its key. Fail-hard: if detection fails, it raises and never
    emits text with un-pseudonymised entities (no silent fallback)."""

    def __init__(
        self,
        key_provider: KeyProvider,
        mapping_store: MappingStore,
        detect: DetectFn | None = None,
        domain: str = DEFAULT_DOMAIN,
        lists: DetectionLists | None = None,
    ):
        self._keys = key_provider
        self._store = mapping_store
        self._domain = domain
        self._deterministic = Pseudonymizer(key_provider, mapping_store, domain)
        self._detect = detect or detect_entities
        # Versioned allow/deny lists (add-detection-feedback); default = none.
        self._lists = lists or DetectionLists()

    def anonymize(self, text: str) -> AnonymizationResult:
        result = self._deterministic.anonymize(text)  # keyed deterministic tokens
        body = result.text
        if not body.strip():
            # The lists in force, also for an empty text: else `only_outdated`
            # selects this document again on every run.
            result.lists_hash = self._lists.hash
            return result
        try:
            entities = self._detect(body)
        except Exception as exc:
            # No pass-through: the text with clear entities never leaves this
            # frame, and the raised error carries none of it.
            raise AnonymizationEngineError(
                "entity detection failed; refusing to emit text with "
                "un-pseudonymised entities"
            ) from exc
        # Its own pattern (particle-names-rule), joined before the lists apply
        # so an existing allow rule on PERSON can still suppress it.
        entities = entities + particle_names.detect(body)
        # Allow/deny lists refine what the detectors found (typed; allow never
        # crosses types). Suppressions are counted, never silent.
        entities, suppressed, public = self._lists.apply_detailed(body, entities)
        hosts = [_host_span(body, b, e) for b, e in self._lists.allowed_spans(body, "URL")]
        body, entity_counts = self._pseudonymize_entities(body, entities, protected=hosts)
        counts = dict(result.counts)
        for label, n in entity_counts.items():
            counts[label] = counts.get(label, 0) + n
        stats = DetectionStats(settings.detection_min_score)
        stats.merge(result.detections)
        winner: dict[str, str] = {}   # value -> label that _pseudonymize_entities used
        for e in person_spans.drop_absorbed(entities):  # one aggregate row per detection; no value, no offset
            if e.text and len(e.text.strip()) >= _MIN_ENTITY_LEN:
                winner.setdefault(e.text, e.entity_type.lower())
                if winner[e.text] == e.entity_type.lower():
                    stats.add(e.layer, e.entity_type, e.score)
        for t, n in suppressed.items():
            stats.add("suppressed_by_list", t, 1.0, n)
        for t, n in public.items():  # public-names-are-not-pii: counts, no value
            stats.add(PUBLIC_LAYER, t, 1.0, n)
        return AnonymizationResult(text=body, counts=counts, detections=stats.to_dict(),
                                   lists_hash=self._lists.hash)

    def _pseudonymize_entities(
        self, text: str, entities: list[Entity],
        protected: list[tuple[int, int]] = (),
    ) -> tuple[str, dict[str, int]]:
        """Replace every detected entity VALUE with a keyed token under its type's
        key — **offset-independent**.

        Earlier this sliced by the detector's ``(start, end)`` offsets; but the
        service reports offsets that need not line up with Python char slicing
        (byte- vs char-offsets on non-ASCII Dutch text, chunk-boundary spans),
        and a mismatch silently dropped the span, leaving clear PII in the index
        — a fail-*open* breach of the cardinal invariant. Instead we match the
        literal values in a single longest-preference pass (so all occurrences go,
        and a value inside a longer one is consumed by it), which cannot leak on
        an offset mismatch. Defense-in-depth: after substitution we strip inserted
        tokens and assert no detected value survives, else we fail hard — the
        index must never hold clear PII.

        Entity values shorter than ``_MIN_ENTITY_LEN`` are skipped: GLiNER emits
        spurious 1-2 char spans on OCR-noisy Dutch text (e.g. "ik", "re") that are
        not PII, and redacting them would both mangle the text (every occurrence
        of a common substring becomes a token) and, worse, guarantee a false
        survivor — such a fragment always recurs in ordinary text, tripping the
        fail-hard check and rejecting the whole document. Structured PII
        (BSN/IBAN/email) is handled by the deterministic pass regardless, and real
        entity PII (names/places/orgs) is >= 3 chars, so this cannot leak."""
        label_of: dict[str, str] = {}
        for e in entities:
            # Op de GESTRIPTE waarde matchen, niet op wat de dienst letterlijk
            # teruggaf. Een span komt binnen met toevallige spatiëring — een
            # dienst die "Naarden " met spatie meldt, bedoelt Naarden. Matchen
            # op "Naarden " mist het woord, want er staat een woordteken
            # achteraan en de grenscontrole slaat dan niet aan; "Naarden" blijft
            # dan leesbaar in de uitvoer en de fail-hard-controle verwerpt het
            # hele document. Gemeten 2026-09-14 op acht Woo-documenten.
            value = e.text.strip() if e.text else ""
            if len(value) >= _MIN_ENTITY_LEN:
                label_of.setdefault(value, e.entity_type.lower())
        if not label_of:
            return text, {}

        # De host van een toegestaan webadres blijft heel (allowed-host-stays-
        # whole, #157). Vervangen gaat op waarde, overal in het document: een
        # naam die elders is gevonden, verdween ook ín het adres dat allow.json
        # leesbaar wil houden -- 133 keer `https://www.[LOCATION:…].nl` na het
        # herverwerken van 2026-09-23. De host gaat er tijdens de vervanging
        # én de overlever-controle uit, als plaatshouder, en komt daarna terug.
        # Alleen de host: een naam in het pad blijft gewoon beschermd.
        text, terug = _hosts_eruit(text, protected)

        counts: dict[str, int] = {}
        waarde_van_token: dict[str, str] = {}

        # Waar staan de tokens die de deterministische laag al plaatste? Daar
        # mag deze laag NIET in vervangen.
        #
        # Gemeten op 2026-09-14: 266 geneste tokens in 150 van de 770
        # documenten, zoals `[POSTCODE:[EMAIL:52a0d245]]`. De deterministische
        # laag maakt `[POSTCODE:007f03af]`, en daarna ziet GLiNER in díé tekst
        # iets wat op een e-mailadres lijkt en vervangt het. Het POSTCODE-token
        # is dan kapot: de pseudoniem-string komt niet meer overeen met de
        # sleutel in de mapping, dus die waarde is niet meer te onthullen.
        #
        # Er lekt niets — er staat nog steeds geen klare PII. Maar het is stil
        # dataverlies, en onthulbaarheid is de hele belofte van deze kant.
        token_spans = [m.span() for m in _PSEUDONYM_RE.finditer(text)]

        def _in_token(pos: int) -> bool:
            return any(begin <= pos < eind for begin, eind in token_spans)

        def repl(match: re.Match[str]) -> str:
            if _in_token(match.start()):
                return match.group(0)      # binnen een bestaand token: afblijven
            value = match.group(0)
            label = label_of[value]
            key = self._keys.current_key(scope=scope_for(self._domain, label.upper()))
            pseudonym = f"[{label.upper()}:{_token(key.material, label, value)}]"
            ciphertext, nonce = encrypt(key.material, value)
            self._store.put(pseudonym, ciphertext, nonce, key.id,
                            norm_version=PROFILE_VERSION)  # idempotent
            counts[label] = counts.get(label, 0) + 1
            waarde_van_token[pseudonym] = value
            return pseudonym

        # Match values only as WHOLE tokens — not as substrings inside larger
        # words — via non-word-char lookarounds. GLiNER emits fragment spans on
        # OCR-noisy Dutch text (e.g. "ene" in "voorzienen", "len" in "bepalen");
        # a bare substring match would both mangle ordinary words and, because
        # such a fragment recurs everywhere, guarantee a false survivor that
        # rejects the whole document. A real name/place is a whole word and is
        # still caught. Longest value first so a value containing a shorter one
        # wins; re.sub does not re-scan the tokens it inserts.
        values = sorted(label_of, key=len, reverse=True)
        alt = "|".join(re.escape(v) for v in values)
        bron = text                      # vóór de vervanging, voor de diagnose
        text = re.compile(r"(?<!\w)(?:" + alt + r")(?!\w)").sub(repl, text)

        # De ingevoegde tokens eruit — maar vervangen door iets dat aan beide
        # kanten dezelfde woord-of-niet-woord-eigenschap heeft als de waarde die
        # er stond. Anders beoordeelt deze controle de woordgrenzen ná de
        # vervanging, terwijl de vervanging ze vóóraf beoordeelt, en dan meet je
        # twee verschillende dingen.
        #
        # Gemeten op 2026-09-14, op acht documenten die hierdoor werden
        # geweigerd. Drie ervan: een waarde van drie tekens kwam vijftien keer
        # woord-begrensd in de bron voor, alle vijftien werden vervangen, en er
        # verscheen er één nieuwe. Dat kan alleen als de vervanging zelf die
        # grens maakt: een buurwoord wordt een token, en een token begint met
        # "[". Het zestiende voorkomen stond in de bron midden in een woord en
        # wordt bewust niet vervangen — dat zou gewone tekst mangelen (zie de
        # toelichting bij _MIN_ENTITY_LEN). Het hoort dus ook geen alarm te zijn.
        #
        # Onbekende tokens (van de deterministische laag, die hier al stonden)
        # krijgen "xx": BSN, IBAN, e-mail en postcode beginnen en eindigen alle
        # vier met een woordteken.
        def _masker(m: re.Match[str]) -> str:
            waarde = waarde_van_token.get(m.group(0))
            if waarde is None:
                return "xx"
            kop = "x" if waarde[0].isalnum() or waarde[0] == "_" else "\x00"
            staart = "x" if waarde[-1].isalnum() or waarde[-1] == "_" else "\x00"
            return kop + staart

        stripped = _PSEUDONYM_RE.sub(_masker, text)
        for value in values:
            grens = r"(?<!\w)" + re.escape(value) + r"(?!\w)"
            if re.search(grens, stripped):
                # Veilige kenmerken van de overlever, géén waarde. Op
                # 2026-09-14 stond deze controle acht documenten tegen te
                # houden en was van buitenaf niet te achterhalen wat er
                # overleefde: twee nabouwpogingen reproduceerden hem niet. Type,
                # lengte en aantal zijn genoeg om de oorzaak te vinden en kunnen
                # niemand identificeren.
                raise AnonymizationInvariantError(
                    "a detected entity value survived pseudonymisation; refusing "
                    "to emit text that may contain clear PII",
                    code="waarde-overleefde-vervanging",
                    kenmerken={
                        "label": label_of[value],
                        "lengte": len(value),
                        "in_bron": len(re.findall(grens, bron)),
                        "na_vervanging": len(re.findall(grens, stripped)),
                        "woorden": len(value.split()),
                        "alnum": value.isalnum(),
                    },
                )
        return terug(text), counts


def _host_span(text: str, begin: int, end: int) -> tuple[int, int]:
    """(begin, eind) van de host binnen het adres text[begin:end]: schema,
    subdomeinen, domein en poort -- tot de eerste `/`, `?` of `#` na het
    schema. Het pad hoort er niet bij."""
    adres = text[begin:end]
    na_schema = adres.find("://")
    start = na_schema + 3 if na_schema >= 0 else 0
    eind = min((i for i in (adres.find(c, start) for c in "/?#") if i >= 0),
               default=len(adres))
    return begin, begin + eind


def _hosts_eruit(text: str, spans) -> tuple[str, Callable[[str], str]]:
    """Vervang elke span door een plaatshouder en geef de tekst plus een
    functie die ze terugzet. Een plaatshouder is \\x02, één teken uit het
    privégebruik-blok, \\x03: geen van drieën is een woordteken, dus geen
    waarde kan erin matchen. (Een volgnummer in cijfers kon dat wel: vanaf
    honderd spans past een gedetecteerde "123" erin.)"""
    stukken: list[str] = []
    uit, vorige = [], 0
    for begin, eind in sorted(spans):
        if begin < vorige:          # overlap: de eerste span dekt het al
            continue
        if len(stukken) == 0x1900:  # blok vol: de rest gewoon vervangen, zoals vroeger
            break
        uit.append(text[vorige:begin])
        uit.append("\x02" + chr(0xE000 + len(stukken)) + "\x03")
        stukken.append(text[begin:eind])
        vorige = eind
    if not stukken:
        return text, lambda t: t
    uit.append(text[vorige:])

    def terug(t: str) -> str:
        return re.sub("\x02([\ue000-\uf8ff])\x03", lambda m: stukken[ord(m.group(1)) - 0xE000], t)
    return "".join(uit), terug


def _current_state(session: Session, document_id: UUID) -> str | None:
    return session.execute(
        select(AuditRecord.to_state)
        .where(AuditRecord.document_id == document_id)
        .order_by(AuditRecord.seq.desc())
        .limit(1)
    ).scalar_one_or_none()


def deanonymize(
    session: Session,
    document_id: UUID,
    text: str,
    key_provider: KeyProvider,
    mapping_store: MappingStore,
    actor: str,
    allowed_types: set[str] | None = None,
    extra_audit: dict | None = None,
) -> str:
    """Recover originals from the store+key and audit-log the access.

    ``allowed_types`` gates the reveal to a set of PII types (e.g. ``{"PERSON"}``);
    a token is revealed only when its type is allowed and its key resolves. When
    ``None``, every resolvable token is revealed (reveal-all). ``extra_audit``
    merges non-PII context into the access record (e.g. the ``grant_id`` that
    authorised it) — the caller is responsible for it carrying no clear value."""
    state = _current_state(session, document_id)
    if state is None:
        raise ValueError("unknown document")

    restored, revealed = _reveal(
        text, allowed_types, mapping_store.get, key_provider.key,
        pseudonym_registry.registered(session, document_id),
    )
    types = sorted({_label_of(p) for p in revealed})
    payload = {
        "pseudonyms": sorted(set(revealed)),
        "types": types,
        "categories": sorted({category_of(t) for t in types}),  # c1/c2/c3, no values
        # Een lijst, altijd. De string "all" werd door elke lezer die hem
        # sorteerde letter voor letter uitgepakt -- het scherm toonde
        # "gevraagd maar niet opgelost: a, l, l". Een veld dat soms een lijst en
        # soms een woord is, is een veld dat iedereen verkeerd leest.
        "requested_types": sorted(allowed_types) if allowed_types else [],
        # Apart, want "niets gevraagd" en "alles gevraagd" zijn verschillend.
        "requested_all": not allowed_types,
        "actor": actor,
    }
    if extra_audit:
        payload.update(extra_audit)
    audit.append(
        session,
        document_id=document_id,
        from_state=state,
        to_state=state,  # access event, not a state transition
        step="deanonymize",
        payload=payload,
    )
    return restored
