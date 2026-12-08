"""Role-swap guard: customer / contractor must sit next to their OWN role label.

A "located" party only proves the string exists in the text, not that it plays the asked role
(the 4B model returned the contractor as customer in the first real-model eval). Each ORG
mention in a page is bound to at most one role label (Заказчик / Тапсырыс беруші vs
Подрядчик / Мердігер) by proximity; a value whose mentions are bound only to the OPPOSITE role is
rejected as ``role_mismatch``. An unlabelled mention gives no evidence and is not rejected.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from qurylys.extraction.llm.locate import InvalidValue, Span, fold
from qurylys.extraction.rules.contract import _ROLE_PRE, FLAGS, ORG, ROLES
from qurylys.extraction.rules.text import PageText

ROLE_MISMATCH = "role_mismatch"
_ORG_RE = re.compile(ORG, FLAGS)
_LABEL_RE = re.compile(
    "|".join(rf"{_ROLE_PRE}(?P<{role}>{pat})\w*" for pat, role in ROLES.values()), FLAGS
)
_CUE = re.compile(r"далее|бұдан\s+әрі|именуем|атал", FLAGS)
_BEFORE_MAX = 40  # label -> org: "Заказчик: ", "Заказчиком выступает "
_AFTER_MAX = 140  # org -> label: "(далее — «Подрядчик»)"
_LETTER_PENALTY = 30


@dataclass(frozen=True)
class _Mention:
    start: int
    end: int
    key: str  # canonical legal form plus folded organisation name


_LEGAL_FORM_KEYS = {"ТОО": "LLP", "ЖШС": "LLP", "АО": "JSC", "АҚ": "JSC", "ИП": "IE", "ЖК": "IE"}  # noqa: RUF001


def _name_key(m: re.Match[str]) -> str:
    # Name alone is not identity: an LLP and a JSC may share the same name.
    # RU/KK spellings of the same legal form remain equivalent.
    form = (m.group("form") or m.group("form2")).upper()
    return f"{_LEGAL_FORM_KEYS[form]}:{fold(m.group('name') or m.group('name2'))[0]}"


def _bindings(
    page: PageText, accept_span: Callable[[Span], bool] | None = None
) -> list[tuple[_Mention, str | None]]:
    """Bind mentions; optional predicate admits the complete label-to-party context."""
    text = page.text
    orgs = [_Mention(m.start("org"), m.end("org"), _name_key(m)) for m in _ORG_RE.finditer(text)]
    labels = [(m.start(), m.end(), m.lastgroup or "") for m in _LABEL_RE.finditer(text)]
    cands: list[tuple[float, int, int]] = []  # cost, label idx, org idx
    for li, (ls, le, _) in enumerate(labels):
        for oi, o in enumerate(orgs):
            if o.start >= le:  # label before org
                gap = text[le : o.start]
                if len(gap) > _BEFORE_MAX:
                    continue
                cost = len(gap) + (_LETTER_PENALTY if re.search(r"[^\W\d_]", gap) else 0)
                lo, hi = le, o.start
            elif o.end <= ls:  # org before label, needs a "hereinafter" cue
                gap = text[o.end : ls]
                if len(gap) > _AFTER_MAX or not _CUE.search(gap):
                    continue
                cost = len(gap)
                lo, hi = o.end, ls
            else:
                continue
            blocked = any(lo <= x.start < hi for k, x in enumerate(orgs) if k != oi) or any(
                lo <= s < hi for k, (s, _e, _r) in enumerate(labels) if k != li
            )
            if not blocked and (
                accept_span is None or accept_span(Span(page, min(ls, o.start), max(le, o.end)))
            ):
                cands.append((cost, li, oi))
    out: dict[int, str] = {}
    used_labels: set[int] = set()
    for _cost, li, oi in sorted(cands):
        if li in used_labels or oi in out:
            continue
        used_labels.add(li)
        out[oi] = labels[li][2]
    return [(o, out.get(i)) for i, o in enumerate(orgs)]


def roles_key(party: str) -> str | None:
    """Party identity: equivalent RU/KK legal form plus folded name (quotes ignored)."""
    m = _ORG_RE.fullmatch(party.strip())
    return _name_key(m) if m else None


def roles_of(
    pages: Sequence[PageText], value: str, *, accept_span: Callable[[Span], bool] | None = None
) -> set[str]:
    """Roles bound to any mention of `value` (a party string) across the pages."""
    vm = _ORG_RE.fullmatch(value.strip())
    if vm is None:
        return set()
    key = _name_key(vm)
    found: set[str] = set()
    for page in pages:
        for mention, role in _bindings(page, accept_span):
            if role and mention.key == key:
                found.add(role)
    return found


def check_role(
    field_name: str,
    value: str,
    span: Span | None,
    pages: Sequence[PageText],
    *,
    accept_span: Callable[[Span], bool] | None = None,
) -> None:
    """Raise InvalidValue(role_mismatch) when the value is bound only to the other role."""
    if field_name not in ROLES:
        return
    want = ROLES[field_name][1]
    roles = roles_of(pages if span is None else [span.page], value, accept_span=accept_span)
    if roles and want not in roles:
        raise InvalidValue(ROLE_MISMATCH)
