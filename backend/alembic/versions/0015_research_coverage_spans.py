"""Research protocol 4.1/7: source project, template, coverage rules, supporting spans.

Revision ID: 0015
Revises: 0014

Only nullable columns are added (no row is rewritten), so the immutability triggers of frozen
datasets and the append-only gold_label trigger are not touched; existing frozen datasets keep
NULLs and their hashes (the new fields join the hashes only when present).
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_CK = "ck_gold_label_span_offsets"


def upgrade() -> None:
    op.add_column("research_sample", sa.Column("source_project", sa.Text(), nullable=True))
    op.add_column("research_sample", sa.Column("template_id", sa.Text(), nullable=True))
    op.add_column(
        "research_dataset", sa.Column("coverage_rules", postgresql.JSONB(), nullable=True)
    )
    op.add_column("gold_label", sa.Column("supporting_span", sa.Text(), nullable=True))
    op.add_column("gold_label", sa.Column("span_char_start", sa.Integer(), nullable=True))
    op.add_column("gold_label", sa.Column("span_char_end", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f(_CK),
        "gold_label",
        "(span_char_start IS NULL AND span_char_end IS NULL)"
        " OR (supporting_span IS NOT NULL AND span_char_start IS NOT NULL"
        " AND span_char_end IS NOT NULL AND span_char_start >= 0"
        " AND span_char_end > span_char_start)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f(_CK), "gold_label", type_="check")
    op.drop_column("gold_label", "span_char_end")
    op.drop_column("gold_label", "span_char_start")
    op.drop_column("gold_label", "supporting_span")
    op.drop_column("research_dataset", "coverage_rules")
    op.drop_column("research_sample", "template_id")
    op.drop_column("research_sample", "source_project")
