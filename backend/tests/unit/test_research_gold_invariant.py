"""gold.invariant_issues: canonical must be in the source (RU_STANDARD) text; forms elsewhere."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

from qurylys.evaluation.models import GoldValue
from qurylys.research.gold import SampleGold, invariant_issues

RU = "Срок выполнения работ: 4,5 месяцев. Договор от 4 сентября 2025 года."
KZ = "Жұмыс мерзімі: 4,5 ай. Шарт 2025 жылғы 4 қыркүйек."


def _variants() -> list[Any]:
    return [
        SimpleNamespace(id=uuid.uuid4(), condition="RU_STANDARD", text=RU),
        SimpleNamespace(id=uuid.uuid4(), condition="KZ_STANDARD", text=KZ),
    ]


def _gold(values: dict[str, GoldValue]) -> SampleGold:
    g = SampleGold(sample_id=1, ref="s", doc_type="contract")
    for fname, val in values.items():
        g.units[(None, fname, "")] = SimpleNamespace(value=val)  # type: ignore[assignment]
    return g


def test_value_in_all_conditions_passes() -> None:
    g = _gold(
        {
            "completion_deadline": GoldValue("DUR:4.5:M:unspecified"),
            "contract_date": GoldValue("2025-09-04"),
        }
    )
    assert invariant_issues(g, _variants()) == []


def test_canonical_must_be_in_source_even_if_form_matches() -> None:
    g = _gold({"completion_deadline": GoldValue("DUR:5:M:unspecified", ("4,5 ай",))})
    issues = invariant_issues(g, _variants())
    assert issues and all(i.startswith("RU_STANDARD:") for i in issues)
    assert "completion_deadline" in issues[0]


def test_accepted_form_counts_only_for_other_conditions() -> None:
    ru_only = "Срок: 90 календарных дней."
    kz_only = "Мерзімі: 3 ай."
    vs = [
        SimpleNamespace(id=uuid.uuid4(), condition="RU_STANDARD", text=ru_only),
        SimpleNamespace(id=uuid.uuid4(), condition="KZ_STANDARD", text=kz_only),
    ]
    bad = _gold({"completion_deadline": GoldValue("DUR:90:D:calendar")})
    assert any(i.startswith("KZ_STANDARD:") for i in invariant_issues(bad, vs))
    ok = _gold({"completion_deadline": GoldValue("DUR:90:D:calendar", ("3 ай",))})
    assert invariant_issues(ok, vs) == []
