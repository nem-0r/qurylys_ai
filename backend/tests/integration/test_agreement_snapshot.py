# ruff: noqa: F811  (the `sf` fixture is re-exported from test_research_pipeline)
"""Agreement is computed on the pre-adjudication A/B snapshot (audit 6a-8), against Postgres."""

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_research_pipeline import load_dataset, sf  # noqa: F401  (fixture re-export)

from qurylys.db.research_models import GoldLabel, ResearchSample
from qurylys.research.dataset import validate_dataset
from qurylys.research.gold import agreement_rows, load_gold

pytestmark = pytest.mark.integration


def _label(s: Session, ds: Any, ref: str, role: str, field: str) -> GoldLabel:
    return s.scalars(
        select(GoldLabel)
        .join(ResearchSample, ResearchSample.id == GoldLabel.sample_id)
        .where(
            ResearchSample.dataset_id == ds,
            ResearchSample.source_doc_ref == ref,
            GoldLabel.role == role,
            GoldLabel.field_name == field,
        )
    ).one()


def _append(s: Session, old: GoldLabel, value: str) -> None:
    s.add(
        GoldLabel(
            sample_id=old.sample_id,
            sample_variant_id=old.sample_variant_id,
            supersedes_id=old.id,
            field_name=old.field_name,
            line_key=old.line_key,
            annotator=old.annotator,
            role=old.role,
            raw_value=value,
            canonical_value=value,
            flag="value",
            guideline_version=old.guideline_version,
            supporting_span=old.supporting_span,
        )
    )


def _contract_number(rows: list[Any]) -> tuple[int, int]:
    (row,) = [r for r in rows if r.doc_type == "contract" and r.field_name == "contract_number"]
    return row.n_units, row.n_agree


def test_revisions_after_adjudication_do_not_change_agreement(sf: sessionmaker[Session]) -> None:
    ds = load_dataset(sf, freeze=False)  # C00 disagrees on contract_number, adjudicated
    with sf() as s:
        before = validate_dataset(s, ds)
        rows_before = agreement_rows(s, ds)
        assert before.ok, before.issues
        # the import interleaves C00's adjudicator label with later A/B labels: no warning
        assert not [w for w in before.warnings if w.code == "ab_labels_after_adjudication"]
        cn = before.agreement["contract_number"]
        assert (cn.n, cn.agreed) == (2, 1)
        assert _contract_number(rows_before) == (2, 1)

    with sf.begin() as s:  # after adjudication: B copies the adjudicator, A revises C01
        adj = _label(s, ds, "SYN-PILOT-C00", "adjudicator", "contract_number")
        _append(
            s, _label(s, ds, "SYN-PILOT-C00", "B", "contract_number"), adj.canonical_value or ""
        )
        _append(s, _label(s, ds, "SYN-PILOT-C01", "A", "currency"), "USD")

    with sf() as s:
        after = validate_dataset(s, ds)
        assert after.agreement == before.agreement
        assert agreement_rows(s, ds) == rows_before
        # the warning is not blocking; gold resolution (latest labels) sees C01 A/B disagree
        assert [i.code for i in after.issues] == ["unresolved_gold"]
        (warn,) = [w for w in after.warnings if w.code == "ab_labels_after_adjudication"]
        assert warn.message.startswith("2 A/B label(s) added or revised after adjudication")
        with pytest.raises(Exception, match="unresolved"):
            load_gold(s, ds)
