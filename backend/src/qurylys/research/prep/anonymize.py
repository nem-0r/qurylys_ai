# ruff: noqa: RUF001, RUF002, RUF003  (Cyrillic/Kazakh text is the product)
"""Deterministic, rule-based pseudonymization for RU/KZ construction documents.

Implements the thesis rule "personal names, signatures, contact details and
confidential commercial information are removed or consistently replaced across
all paired versions before API submission".

Design
------
* Pure regex/dictionary logic. No model, no network, no randomness.
* One shared mapping ``(category, normalized original) -> pseudonym``. The same
  entity gets the same replacement in every version (RU/KK/MIXED x STANDARD/
  VARIANT) as long as the same ``Pseudonymizer`` instance (or an instance
  restored from the exported mapping) is used. Use :meth:`Pseudonymizer.apply_all`.
* Pseudonym numbers follow order of first appearance; ``apply_all`` processes
  versions in sorted-name order, so results do not depend on dict insertion order.
* Gold fields are never touched: amounts, dates, quantities, unit prices,
  contract numbers, item/norm codes. Organization names are gold fields as well
  and are replaced ONLY with ``pseudonymize_orgs=True`` (then gold annotations
  must use the ``ORG_A`` pseudonym).
* Idempotent: placeholders produced by this module are recognized and skipped.

SECURITY: the exported mapping (:meth:`Pseudonymizer.to_json` / ``save``) contains
the original (normalized) sensitive strings. Store it ONLY under ``var/``
(git-ignored), never in git, never send it to a hosted API. The salt is not
stored in the mapping.

Known limitations (recall is not 100%): person names are found only in the
patterns listed in ``_person_candidates`` (``Фамилия И.О.``, ``И.О. Фамилия``,
``Фамилия Имя Отчество`` with patronymic suffix, and 1-2 name words right after
role triggers such as "в лице"/"директор"/"атынан"); a bare surname, Latin-script
names, and unusual declensions are not detected. Case endings are only crudely
stemmed. Organizations are detected only as ``<legal form> «Name»`` and later
bare ``«Name»`` occurrences of an already known organization.
"""

from __future__ import annotations

import hmac
import json
import re
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict

_UP: Final = "А-ЯЁӘҒҚҢӨҰҮҺІ"
_LO: Final = "а-яёәғқңөұүһі"
_WORD: Final = rf"[{_UP}][{_LO}]{{2,}}(?:-[{_UP}][{_LO}]{{2,}})?"
_PATR: Final = (
    rf"[{_UP}][{_LO}]*(?:(?:вич|ьич)(?:а|у|ем)?|вн(?:а|ы|е|у|ой))"
    rf"|[{_UP}][{_LO}]*(?:ұлы|қызы|улы|кызы|оглы)"
)

# Words that look like surnames in "<Word> И.О." but are roles/labels.
_STOPWORDS: Final = frozenset(
    [
        "директор",
        "директора",
        "директору",
        "директоры",
        "генеральный",
        "главный",
        "исполнительный",
        "заказчик",
        "подрядчик",
        "исполнитель",
        "субподрядчик",
        "инженер",
        "прораб",
        "руководитель",
        "представитель",
        "начальник",
        "бухгалтер",
        "менеджер",
        "подпись",
        "приложение",
        "раздел",
        "пункт",
        "смета",
        "акт",
        "договор",
        "статья",
        "глава",
        "басшы",
        "бас",
        "инженері",
        "жетекші",
        "өкілі",
        "тапсырыс",
        "беруші",
        "мердігер",
        "орындаушы",
        "қолы",
    ]
)

_P1: Final = re.compile(rf"(?<![\w-])({_WORD})\s+([{_UP}])\.\s?([{_UP}])\.")
_P2: Final = re.compile(rf"(?<!\w)([{_UP}])\.\s?([{_UP}])\.\s?({_WORD})(?!\w)")
_P3: Final = re.compile(rf"(?<![\w-])({_WORD})\s+([{_UP}][{_LO}]{{2,}})\s+({_PATR})(?!\w)")
_P3B: Final = re.compile(rf"(?<![\w-])([{_UP}][{_LO}]{{2,}})\s+({_PATR})\s+({_WORD})(?!\w)")
_P_TRIGGER: Final = re.compile(
    rf"(?i:в\s+лице(?:\s+[{_LO}]+){{0,3}}?|директор\w*|атынан|өкілі|басшысы)\s+"
    rf"({_WORD})\s+({_WORD})(?!\w)"
)
_NOT_INITIALS: Final = frozenset({"МП", "МО"})

_IBAN: Final = re.compile(r"(?<![0-9A-Za-z])KZ(?: ?[0-9A-Z]){18}(?![0-9A-Za-z])")
_EMAIL: Final = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL: Final = re.compile(r"(?:https?://|www\.)[^\s<>\"«»]+")
_BIC: Final = re.compile(
    r"(?i:БИК|BIK|SWIFT|BIC)[\s:№]*(?P<v>[A-Z0-9]{8}(?:[A-Z0-9]{3})?)(?![A-Za-z0-9])"
)
_BIN_KW: Final = re.compile(
    r"(?i:БИН/ИИН|ИИН/БИН|БИН|ИИН|БСН|ЖСН|BIN|IIN)[\s:№/.\-]*(?P<v>\d(?: ?\d){11})(?!\d)"
)
_BIN_BARE: Final = re.compile(r"(?<![\d.,])\d{12}(?!\d|[.,]\d)")
_PHONE: Final = re.compile(
    r"(?<![\w+.,/-])(?:\+7|8|7)[ \t-]?\(?\d{3}\)?[ \t-]?\d{3}[ \t-]?\d{2}[ \t-]?\d{2}(?!\d|[.,]\d)"
)
_PHONE_KW: Final = re.compile(r"(?i:тел\w*|phone|факс|моб\w*)[ \t.:№-]*(?P<v>[78]\d{10})(?![\d.,])")
_STAMP: Final = re.compile(r"(?<!\w)[МM]\.\s?[ПOО]\.")
_SIGNATURE: Final = re.compile(
    r"(?i:(?<!\w)(?:подпись|қолы|қол)(?!\w))[ \t]*[:：][ \t]*(?P<v>[^\n]*?)[ \t]*$", re.M
)
_ADDRESS: Final = re.compile(
    r"(?i:(?<!\w)(?:адрес\w*|мекен[- ]?жай\w*))[ \t]*[:：][ \t]*(?P<v>[^\n]*?)[ \t.;,]*$", re.M
)
_ORG: Final = re.compile(
    r"(?<!\w)(?:ТОО|АО|ЗАО|ООО|ИП|ЖШС|АҚ|ЖК|РГП|ГКП)\s*[«\"“„](?P<v>[^»\"”\n]{2,100}?)[»\"”“]"
)
_QUOTED: Final = re.compile(r"[«\"“„](?P<v>[^»\"”\n]{2,100}?)[»\"”“]")

_PLACEHOLDER_RES: Final[dict[str, re.Pattern[str]]] = {
    "BIN": re.compile(r"0{8}\d{4}"),
    "IBAN": re.compile(r"KZ0{14}\d{4}"),
    "ADDRESS": re.compile(r"ADDRESS_[A-Z]+"),
    "BIC": re.compile(r"BICKZ[A-Z]+"),
}


def _letter_code(n: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA (bijective base 26, no digits)."""
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


_PRIORITY: Final[dict[str, int]] = {
    "ADDRESS": 0,
    "IBAN": 1,
    "EMAIL": 2,
    "URL": 3,
    "BIC": 4,
    "BIN": 5,
    "PHONE": 6,
    "ORG": 7,
    "STAMP": 8,
    "PERSON": 9,
    "SIGNATURE": 10,
}
_CONSTANT_TOKENS: Final = {"STAMP": "[STAMP]", "SIGNATURE": "[SIGNATURE]"}


class Replacement(BaseModel):
    """One applied replacement. Never contains the original text."""

    model_config = ConfigDict(frozen=True)

    category: str
    start: int
    end: int
    pseudonym: str
    key_id: str  # salted HMAC of the normalized original, for audit without leaking it


class AnonymizationReport(BaseModel):
    """Counts per category (cumulative over all ``apply`` calls of one instance)."""

    replacements: dict[str, int]
    unique_entities: dict[str, int]


@dataclass(frozen=True)
class _Cand:
    start: int
    end: int
    category: str
    key: str


_SURNAME_ENDINGS: Final = ("ого", "ому", "ым", "ом", "ем", "ой", "ей", "ою", "а", "у", "ы", "е")


def _stem_surname(word: str) -> str:
    w = word.casefold()
    for end in _SURNAME_ENDINGS:
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[: -len(end)]
    return w


def _person_key(surname: str, first: str) -> str:
    return f"{_stem_surname(surname)}|{first.casefold()[:1]}"


def _digits(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit())


def _plausible_month(d12: str) -> bool:
    return 1 <= int(d12[2:4]) <= 12


class Pseudonymizer:
    """Shared-mapping pseudonymizer. See module docstring (mapping goes ONLY under var/)."""

    def __init__(
        self,
        seed_salt: str,
        *,
        pseudonymize_orgs: bool = False,
        mapping: dict[str, dict[str, str]] | None = None,
    ) -> None:
        if not seed_salt:
            raise ValueError("seed_salt must be non-empty")
        self._salt = seed_salt.encode("utf-8")
        self.pseudonymize_orgs = pseudonymize_orgs
        self._map: dict[str, dict[str, str]] = {c: dict(v) for c, v in (mapping or {}).items()}
        self._counts: Counter[str] = Counter()

    # ----- mapping export -----
    @property
    def mapping(self) -> dict[str, dict[str, str]]:
        """Copy of ``{category: {normalized original: pseudonym}}`` (SENSITIVE)."""
        return {c: dict(v) for c, v in self._map.items()}

    def to_json(self) -> str:
        return json.dumps(
            {"version": 1, "pseudonymize_orgs": self.pseudonymize_orgs, "entries": self.mapping},
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )

    def save(self, path: Path) -> None:
        """Write the mapping JSON. Caller must pick a location under var/."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, seed_salt: str, path: Path) -> Pseudonymizer:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            seed_salt,
            pseudonymize_orgs=bool(data.get("pseudonymize_orgs", False)),
            mapping=data["entries"],
        )

    def report(self) -> AnonymizationReport:
        return AnonymizationReport(
            replacements=dict(sorted(self._counts.items())),
            unique_entities={c: len(v) for c, v in sorted(self._map.items()) if v},
        )

    # ----- public API -----
    def apply(self, text: str) -> tuple[str, list[Replacement]]:
        accepted = self._resolve(self._collect(text))
        out: list[str] = []
        repl: list[Replacement] = []
        pos = 0
        for c in accepted:
            pseudo = self._pseudonym(c.category, c.key)
            out.append(text[pos : c.start])
            out.append(pseudo)
            pos = c.end
            repl.append(
                Replacement(
                    category=c.category,
                    start=c.start,
                    end=c.end,
                    pseudonym=pseudo,
                    key_id=self._key_id(c.category, c.key),
                )
            )
            self._counts[c.category] += 1
        out.append(text[pos:])
        return "".join(out), repl

    def apply_all(self, versions: dict[str, str]) -> dict[str, str]:
        """Apply ONE shared mapping to all versions (deterministic numbering)."""
        done = {name: self.apply(versions[name])[0] for name in sorted(versions)}
        return {name: done[name] for name in versions}

    # ----- internals -----
    def _key_id(self, category: str, key: str) -> str:
        msg = f"{category}\x00{key}".encode()
        return hmac.new(self._salt, msg, sha256).hexdigest()[:12]

    def _pseudonym(self, category: str, key: str) -> str:
        if category in _CONSTANT_TOKENS:
            return _CONSTANT_TOKENS[category]
        entries = self._map.setdefault(category, {})
        if key in entries:
            return entries[key]
        n = len(entries) + 1
        # Pseudonyms of values without digits use letter codes (A, B, ..., Z, AA, ...): a digit
        # suffix would add a numeric token. BIN, IBAN and PHONE replace digit runs with digits.
        code = _letter_code(n)
        pseudo = {
            "PERSON": f"PERSON_{code}",
            "ORG": f"ORG_{code}",
            "ADDRESS": f"ADDRESS_{code}",
            "BIN": f"{n:012d}",
            "IBAN": f"KZ{n:018d}",
            "PHONE": f"+7000000{n:04d}",
            "EMAIL": f"email{code.lower()}@example.invalid",
            "URL": f"https://example.invalid/{code.lower()}",
            "BIC": f"BICKZ{code}",
        }[category]
        entries[key] = pseudo
        return pseudo

    def _is_placeholder(self, category: str, s: str) -> bool:
        if any(s == v for v in self._map.get(category, {}).values()):
            return True
        if category == "EMAIL":
            return s.endswith("@example.invalid")
        if category == "URL":
            return "example.invalid" in s
        if category == "PHONE":
            return _digits(s)[-10:].startswith("000000")
        pat = _PLACEHOLDER_RES.get(category)
        return bool(pat and pat.fullmatch(s.replace(" ", "")))

    @staticmethod
    def _resolve(cands: list[_Cand]) -> list[_Cand]:
        ordered = sorted(cands, key=lambda c: (_PRIORITY[c.category], c.start, c.start - c.end))
        taken: list[_Cand] = []
        for c in ordered:
            if all(c.end <= t.start or c.start >= t.end for t in taken):
                taken.append(c)
        return sorted(taken, key=lambda c: c.start)

    def _collect(self, text: str) -> list[_Cand]:
        found: list[_Cand] = []

        def add(cat: str, start: int, end: int, key: str) -> None:
            if start < end and not self._is_placeholder(cat, text[start:end]):
                found.append(_Cand(start, end, cat, key))

        for m in _ADDRESS.finditer(text):
            v = m.group("v")
            if re.search(r"\w", v) and not re.fullmatch(r"[_\W]*", v):
                add("ADDRESS", m.start("v"), m.end("v"), " ".join(v.casefold().split()))
        for m in _IBAN.finditer(text):
            add("IBAN", m.start(), m.end(), m.group().replace(" ", ""))
        for m in _EMAIL.finditer(text):
            add("EMAIL", m.start(), m.end(), m.group().casefold())
        for m in _URL.finditer(text):
            raw = m.group().rstrip(".,;:)!?")
            add("URL", m.start(), m.start() + len(raw), raw.casefold().rstrip("/"))
        for m in _BIC.finditer(text):
            add("BIC", m.start("v"), m.end("v"), m.group("v"))
        for m in _BIN_KW.finditer(text):
            add("BIN", m.start("v"), m.end("v"), _digits(m.group("v")))
        for m in _BIN_BARE.finditer(text):
            if _plausible_month(m.group()):
                add("BIN", m.start(), m.end(), m.group())
        for m in _PHONE.finditer(text):
            s = m.group()
            if not s.startswith("+7") and s.isdigit():
                continue  # bare 11-digit run without formatting: could be an amount/code
            add("PHONE", m.start(), m.end(), _digits(s)[-10:])
        for m in _PHONE_KW.finditer(text):
            add("PHONE", m.start("v"), m.end("v"), m.group("v")[-10:])
        for m in _STAMP.finditer(text):
            add("STAMP", m.start(), m.end(), "stamp")
        for m in _SIGNATURE.finditer(text):
            v = m.group("v")
            rest = v.replace("[SIGNATURE]", "").replace("[STAMP]", "")
            if re.search(r"[^\W\d_]", rest) and not re.search(r"\d", rest):
                add("SIGNATURE", m.start("v"), m.end("v"), "signature")
        for start, end, key in self._person_candidates(text):
            add("PERSON", start, end, key)
        if self.pseudonymize_orgs:
            known = set(self._map.get("ORG", {}))
            for m in _ORG.finditer(text):
                key = " ".join(m.group("v").casefold().split())
                known.add(key)
                add("ORG", m.start(), m.end(), key)
            for m in _QUOTED.finditer(text):
                key = " ".join(m.group("v").casefold().split())
                if key in known:
                    add("ORG", m.start(), m.end(), key)
        return found

    @staticmethod
    def _person_candidates(text: str) -> list[tuple[int, int, str]]:
        res: list[tuple[int, int, str]] = []

        def ok(*words: str) -> bool:
            return all(w.casefold() not in _STOPWORDS for w in words)

        for m in _P1.finditer(text):
            if ok(m.group(1)) and m.group(2) + m.group(3) not in _NOT_INITIALS:
                res.append((m.start(), m.end(), _person_key(m.group(1), m.group(2))))
        for m in _P2.finditer(text):
            if ok(m.group(3)) and m.group(1) + m.group(2) not in _NOT_INITIALS:
                res.append((m.start(), m.end(), _person_key(m.group(3), m.group(1))))
        for m in _P3.finditer(text):
            if ok(m.group(1), m.group(2)):
                res.append((m.start(), m.end(), _person_key(m.group(1), m.group(2))))
        for m in _P3B.finditer(text):
            if ok(m.group(1), m.group(3)):
                res.append((m.start(), m.end(), _person_key(m.group(3), m.group(1))))
        for m in _P_TRIGGER.finditer(text):
            if ok(m.group(1), m.group(2)):
                res.append((m.start(1), m.end(2), _person_key(m.group(1), m.group(2))))
        return res
