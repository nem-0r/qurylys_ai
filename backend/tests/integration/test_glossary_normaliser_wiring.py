"""Dataset validation reports glossary value terms the normaliser splits (protocol A6/A7)."""

import pytest
from sqlalchemy import text, update
from sqlalchemy.orm import Session, sessionmaker
from test_research_pipeline import load_dataset, sf  # noqa: F401 - fixture

from qurylys.db.research_models import Glossary, GlossaryTerm, ResearchDataset
from qurylys.research.dataset import validate_dataset

pytestmark = pytest.mark.integration


def test_split_unit_term_is_reported(sf: sessionmaker[Session]) -> None:  # noqa: F811
    ds = load_dataset(sf, freeze=False)
    with sf.begin() as s:
        s.execute(text("SET LOCAL session_replication_role = replica"))
        g = Glossary(name="normaliser-wiring", version=1)
        s.add(g)
        s.flush()
        # "100 м3" is a scaled unit: it must not normalise like "м3"
        s.add(
            GlossaryTerm(
                glossary_id=g.id,
                concept_key="unit_m3",
                language="ru",
                standard_form="м3",
                variant_form="100 м3",
                category="unit",
                attestation="synthetic",
                valid_a=True,
                valid_b=True,
                status="accepted",
            )
        )
        s.execute(update(ResearchDataset).where(ResearchDataset.id == ds).values(glossary_id=g.id))
    with sf() as s:
        report = validate_dataset(s, ds, profile="product_default")
    found = [i for i in report.issues + report.warnings if i.code == "glossary_normaliser"]
    assert found and "unit_m3" in found[0].message
