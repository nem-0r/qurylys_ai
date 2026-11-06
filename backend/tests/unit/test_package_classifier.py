"""Package classification is conservative, evidence-bearing and independent of filenames."""

import pytest

from qurylys.packages.classifier import classify
from qurylys.packages.schemas import TemplateInput
from qurylys.packages.service import requirements


def block(text: str) -> dict:
    return {
        "page_no": 1,
        "text": text,
        "bbox": [1, 2, 10, 20],
        "page_width": 600,
        "page_height": 800,
    }


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("Договор №1", "contract"),
        ("Шарт №2", "contract"),
        ("Ведомость объемов работ", "boq"),
        ("Жұмыс көлемдері", "boq"),
        ("DRAWING 01", "drawing"),
        ("СПЕЦИФИКАЦИЯ", "specification"),
    ],
)
def test_title_match_has_actual_page_and_bbox(title: str, kind: str) -> None:
    result = classify([block(title)], "unknown")
    assert result["classification"] == kind
    assert result["evidence"][0]["page_no"] == 1
    assert result["evidence"][0]["bbox"] == [1, 2, 10, 20]


def test_ambiguous_or_conflicting_titles_are_not_guessed() -> None:
    assert classify([block("CONTRACT\nDRAWING")], "unknown")["classification"] == "unknown"
    result = classify([block("DRAWING")], "contract")
    assert result["classification"] == "unknown" and result["reason"] == "declared_title_conflict"
    assert classify([block("unrelated contents")], "unknown")["status"] == "unclassified"


def test_user_declared_type_is_explicit_metadata_not_fake_text_evidence() -> None:
    result = classify([], "contract")
    assert result["reason"] == "user_declared"
    assert result["evidence"] == [{"source": "declared_type", "value": "contract"}]


def test_checklist_exact_missing_item_and_dismissed_document_not_counted() -> None:
    items = [
        {"kind": "contract", "label": "Contract", "min_count": 1},
        {"kind": "drawing", "label": "Drawing", "min_count": 1},
    ]
    docs = [
        {"classification": "contract", "status": "classified"},
        {"classification": "drawing", "status": "not_checked"},
    ]
    result = requirements(items, docs)
    assert [(r["kind"], r["status"]) for r in result] == [
        ("contract", "present"),
        ("drawing", "missing"),
    ]
    docs[0]["decision_action"] = "dismiss"
    assert requirements(items, docs)[0]["status"] == "missing"


def test_duplicate_template_kinds_are_rejected() -> None:
    with pytest.raises(ValueError):
        TemplateInput.model_validate(
            {
                "name": "User list",
                "items": [{"kind": "contract", "label": "A"}, {"kind": "contract", "label": "B"}],
            }
        )
