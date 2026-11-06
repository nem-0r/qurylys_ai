"""Research tables (docs/DATA_MODEL.md, research section). Enums are text + CHECK.

Immutability rules (frozen datasets/configs, append-only labels and ledger, terminal model
calls) are enforced by DB triggers created in migration 0003; they are invisible to Alembic
autogenerate, so `alembic check` only covers columns/constraints/indexes.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from qurylys.db.ids import new_id
from qurylys.db.session import Base

DATASET_KINDS = ("pilot", "final", "synthetic")
CONDITIONS = (
    "RU_STANDARD",
    "RU_VARIANT",
    "KZ_STANDARD",
    "KZ_VARIANT",
    "MIXED_STANDARD",
    "MIXED_VARIANT",
)
RUN_KINDS = ("pilot", "final")
# 'paused' is an addition to DATA_MODEL: pause/resume is a first-class run state (BP-09 A2).
RUN_STATUSES = (
    "planned",
    "in_progress",
    "paused",
    "completed",
    "incomplete",
    "failed",
    "cancelled",
)
CALL_STATUSES = ("pending", "started", "terminal")
CALL_OUTCOMES = ("ok", "invalid_json", "schema_error", "infra_failure")
LEDGER_PURPOSES = ("extraction", "research", "chat", "embedding", "other")
LEDGER_OUTCOMES = ("ok", "model_failure", "infra_failure", "budget_refused")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=new_id)


class Glossary(Base):
    __tablename__ = "glossary"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_glossary_name_version"),)

    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()


class GlossaryTerm(Base):
    __tablename__ = "glossary_term"
    __table_args__ = (
        UniqueConstraint(
            "glossary_id", "concept_key", "language", name="uq_glossary_term_concept_language"
        ),
        CheckConstraint(_in("language", ("ru", "kk")), name="language"),
        CheckConstraint(
            _in("category", ("role_label", "document_label", "field_label", "boq_header", "unit")),
            name="category",
        ),
        CheckConstraint(_in("status", ("candidate", "accepted", "rejected")), name="status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    glossary_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("glossary.id", ondelete="CASCADE"))
    concept_key: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    standard_form: Mapped[str] = mapped_column(Text)
    variant_form: Mapped[str] = mapped_column(Text)
    field_scope: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    category: Mapped[str] = mapped_column(Text)
    attestation: Mapped[str] = mapped_column(Text)
    valid_a: Mapped[bool | None] = mapped_column(Boolean)
    valid_b: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(Text, default="candidate", server_default="candidate")


class ResearchDataset(Base):
    __tablename__ = "research_dataset"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_research_dataset_name_version"),
        CheckConstraint(_in("kind", DATASET_KINDS), name="kind"),
    )

    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    hosted_use_permitted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    glossary_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("glossary.id"))
    coverage_rules: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts()


class ResearchSample(Base):
    __tablename__ = "research_sample"
    __table_args__ = (
        UniqueConstraint("dataset_id", "source_doc_ref", name="uq_research_sample_source_doc_ref"),
        CheckConstraint(
            _in("origin", ("public", "permission_granted", "synthetic")), name="origin"
        ),
        CheckConstraint(_in("doc_type", ("contract", "boq")), name="doc_type"),
        CheckConstraint(
            _in("anonymization_status", ("pending", "done", "not_needed")),
            name="anonymization_status",
        ),
        CheckConstraint(
            _in(
                "status",
                (
                    "candidate",
                    "provenance_ok",
                    "text_verified",
                    "labeled",
                    "adjudicated",
                    "locked",
                    "excluded",
                ),
            ),
            name="status",
        ),
        Index("ix_research_sample_source_doc_group", "source_doc_group"),
        Index("ix_research_sample_dataset_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_dataset.id"))
    doc_type: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(Text)
    source_doc_ref: Mapped[str] = mapped_column(Text)
    source_doc_group: Mapped[str] = mapped_column(Text)
    source_project: Mapped[str | None] = mapped_column(Text)
    template_id: Mapped[str | None] = mapped_column(Text)
    provenance_url: Mapped[str | None] = mapped_column(Text)
    source_file_sha256: Mapped[str | None] = mapped_column(String(64))
    obtained_at: Mapped[date | None] = mapped_column(Date)
    license_note: Mapped[str] = mapped_column(Text)
    anonymized_by: Mapped[str | None] = mapped_column(Text)
    anonymization_status: Mapped[str] = mapped_column(
        Text, default="pending", server_default="pending"
    )
    text_verified_by: Mapped[str | None] = mapped_column(Text)
    text_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    selection_rank: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, default="candidate", server_default="candidate")
    excluded_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class SampleVariant(Base):
    __tablename__ = "sample_variant"
    __table_args__ = (
        UniqueConstraint("sample_id", "condition", name="uq_sample_variant_sample_condition"),
        CheckConstraint(_in("condition", CONDITIONS), name="condition"),
        CheckConstraint(_in("language", ("ru", "kk", "mixed")), name="language"),
        CheckConstraint(_in("terminology", ("standard", "variant")), name="terminology"),
        CheckConstraint(
            _in(
                "construction_method",
                (
                    "original",
                    "bilingual_original",
                    "human_translation",
                    "mt_postedited",
                    "glossary_substitution",
                    "mixed_rule",
                ),
            ),
            name="construction_method",
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_sample.id"))
    condition: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    terminology: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(String(64))
    construction_method: Mapped[str] = mapped_column(Text)
    substitution_log: Mapped[list[Any] | None] = mapped_column(JSONB)
    substitution_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    segment_language_map: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    invariants_passed: Mapped[bool | None] = mapped_column(Boolean)
    verified_by: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GoldLine(Base):
    __tablename__ = "gold_line"
    __table_args__ = (
        UniqueConstraint("sample_id", "line_key", name="uq_gold_line_sample_line_key"),
        UniqueConstraint("sample_id", "row_order", name="uq_gold_line_sample_row_order"),
    )

    id: Mapped[uuid.UUID] = _pk()
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_sample.id"))
    line_key: Mapped[str] = mapped_column(Text)
    row_order: Mapped[int] = mapped_column(Integer)
    item_code_canonical: Mapped[str] = mapped_column(Text)


class GoldLabel(Base):
    """Append-only (trigger rejects UPDATE/DELETE). Corrections add rows via supersedes_id."""

    __tablename__ = "gold_label"
    __table_args__ = (
        CheckConstraint(_in("role", ("A", "B", "adjudicator")), name="role"),
        CheckConstraint(_in("flag", ("value", "not_present", "ambiguous")), name="flag"),
        CheckConstraint(
            "role <> 'adjudicator' OR rationale IS NOT NULL", name="adjudicator_rationale"
        ),
        CheckConstraint(
            "(span_char_start IS NULL AND span_char_end IS NULL)"
            " OR (supporting_span IS NOT NULL AND span_char_start IS NOT NULL"
            " AND span_char_end IS NOT NULL AND span_char_start >= 0"
            " AND span_char_end > span_char_start)",
            name="span_offsets",
        ),
        Index("ix_gold_label_sample_id", "sample_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_sample.id"))
    sample_variant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sample_variant.id"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("gold_label.id"))
    field_name: Mapped[str] = mapped_column(Text)
    line_key: Mapped[str] = mapped_column(Text, default="", server_default="")
    annotator: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    raw_value: Mapped[str | None] = mapped_column(Text)
    canonical_value: Mapped[str | None] = mapped_column(Text)
    accepted_forms: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    flag: Mapped[str] = mapped_column(Text, default="value", server_default="value")
    rationale: Mapped[str | None] = mapped_column(Text)
    guideline_version: Mapped[str | None] = mapped_column(Text)
    normalization_sha256: Mapped[str | None] = mapped_column(String(64))
    # RD 7: verbatim evidence for every non-NOT_PRESENT value, located in the condition text
    supporting_span: Mapped[str | None] = mapped_column(Text)
    span_char_start: Mapped[int | None] = mapped_column(Integer)
    span_char_end: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ExperimentConfig(Base):
    """Immutable once frozen (trigger). Changes create a new row with derived_from_id."""

    __tablename__ = "experiment_config"
    __table_args__ = (
        UniqueConstraint(
            "name", "prompt_version", "model_id", name="uq_experiment_config_name_prompt_model"
        ),
        CheckConstraint(_in("path", ("A", "B")), name="path"),
        CheckConstraint(_in("status", ("draft", "frozen", "superseded")), name="status"),
        CheckConstraint("repetitions >= 1", name="repetitions"),
    )

    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text, default="A", server_default="A")
    derived_from_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("experiment_config.id"))
    status: Mapped[str] = mapped_column(Text, default="draft", server_default="draft")
    provider: Mapped[str] = mapped_column(Text)
    model_id: Mapped[str] = mapped_column(Text)
    model_version: Mapped[str | None] = mapped_column(Text)
    model_digest: Mapped[str | None] = mapped_column(Text)
    is_hosted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    hosted_opt_in: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    prompt_version: Mapped[str] = mapped_column(Text)
    # {doc_type: {"system": str, "user": str}}; user contains the {document_text} placeholder.
    prompt_template_text: Mapped[dict[str, Any]] = mapped_column(JSONB)
    prompt_sha256: Mapped[str | None] = mapped_column(String(64))
    # {doc_type: JSON schema}
    output_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    schema_sha256: Mapped[str | None] = mapped_column(String(64))
    glossary_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("glossary.id"))
    normalization_sha256: Mapped[str | None] = mapped_column(String(64))
    scoring_sha256: Mapped[str | None] = mapped_column(String(64))
    analysis_plan_sha256: Mapped[str | None] = mapped_column(String(64))
    call_order_seed: Mapped[int] = mapped_column(BigInteger)
    model_seed: Mapped[int] = mapped_column(BigInteger)
    bootstrap_seed: Mapped[int] = mapped_column(BigInteger)
    bootstrap_resamples: Mapped[int] = mapped_column(Integer, default=2000, server_default="2000")
    repetitions: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    budget_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    software_versions: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    freeze_manifest: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    freeze_sha256: Mapped[str | None] = mapped_column(String(64))
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    frozen_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class ExperimentRun(Base):
    __tablename__ = "experiment_run"
    __table_args__ = (
        CheckConstraint(_in("kind", RUN_KINDS), name="kind"),
        CheckConstraint(_in("status", RUN_STATUSES), name="status"),
        # One analysed final run per frozen config (D24).
        Index(
            "uq_experiment_run_one_final_per_config",
            "config_id",
            unique=True,
            postgresql_where=text("kind = 'final' AND status <> 'cancelled'"),
        ),
        Index("ix_experiment_run_status", "status"),
    )

    id: Mapped[uuid.UUID] = _pk()
    config_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiment_config.id"))
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_dataset.id"))
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="planned", server_default="planned")
    failure_reason: Mapped[str | None] = mapped_column(Text)
    planned_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    terminal_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    model_failed_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    infra_failed_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()


class ModelCall(Base):
    """One planned research call. Rows are pre-created; terminal rows are immutable (trigger)."""

    __tablename__ = "model_call"
    __table_args__ = (
        UniqueConstraint(
            "experiment_run_id",
            "sample_variant_id",
            "repetition_index",
            name="uq_model_call_run_variant_repetition",
        ),
        UniqueConstraint(
            "experiment_run_id", "order_position", name="uq_model_call_run_order_position"
        ),
        CheckConstraint(_in("status", CALL_STATUSES), name="status"),
        CheckConstraint("outcome IS NULL OR " + _in("outcome", CALL_OUTCOMES), name="outcome"),
        CheckConstraint(
            "failure_kind IS NULL OR " + _in("failure_kind", ("none", "model", "infra")),
            name="failure_kind",
        ),
        CheckConstraint("status <> 'terminal' OR outcome IS NOT NULL", name="terminal_outcome"),
        Index("ix_model_call_run_status", "experiment_run_id", "status"),
        Index(
            "ix_model_call_claim_token",
            "claim_token",
            postgresql_where=text("status = 'started'"),
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    experiment_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiment_run.id"))
    sample_variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sample_variant.id"))
    repetition_index: Mapped[int] = mapped_column(SmallInteger)
    order_position: Mapped[int] = mapped_column(Integer)
    model_seed_used: Mapped[int | None] = mapped_column(BigInteger)
    rendered_prompt_text: Mapped[str] = mapped_column(Text)
    rendered_prompt_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    outcome: Mapped[str | None] = mapped_column(Text)
    failure_kind: Mapped[str | None] = mapped_column(Text)
    finish_reason: Mapped[str | None] = mapped_column(Text)
    raw_text: Mapped[str | None] = mapped_column(Text)
    parsed_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Fencing token of the current claim (fresh uuid per pending -> started transition).
    claim_token: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class LlmBudgetReservation(Base):
    """Cross-process hosted-budget reservation (API + workers). Written by BudgetGuard through
    DbLedgerWriter.reserve() under a transaction-scoped advisory lock; open = released_at IS NULL
    and expires_at > now() (expired rows are ignored: crash safety)."""

    __tablename__ = "llm_budget_reservation"
    __table_args__ = (
        CheckConstraint("estimate_usd >= 0", name="estimate_nonneg"),
        Index(
            "ix_llm_budget_reservation_open",
            "expires_at",
            postgresql_where=text("released_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    purpose: Mapped[str] = mapped_column(Text)
    estimate_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6))
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # provenance, so an expired unreleased hold can be charged to the ledger (never forgotten)
    provider: Mapped[str | None] = mapped_column(Text)
    model_id: Mapped[str | None] = mapped_column(Text)


class LlmCallLedger(Base):
    """Append-only (trigger). One row per provider attempt, any purpose, hosted or local."""

    __tablename__ = "llm_call_ledger"
    __table_args__ = (
        CheckConstraint(_in("purpose", LEDGER_PURPOSES), name="purpose"),
        CheckConstraint(_in("outcome", LEDGER_OUTCOMES), name="outcome"),
        CheckConstraint(
            "failure_kind IS NULL OR " + _in("failure_kind", ("model", "infra")),
            name="failure_kind",
        ),
        Index("ix_llm_call_ledger_is_hosted_created_at", "is_hosted", "created_at"),
        Index("ix_llm_call_ledger_model_call_id", "model_call_id"),
        # per-run cost sum / attempt timeline (research progress, analysis)
        Index("ix_llm_call_ledger_run_attempt", "experiment_run_id", "attempt_no", "created_at"),
    )

    id: Mapped[uuid.UUID] = _pk()
    purpose: Mapped[str] = mapped_column(Text)
    model_call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_call.id"))
    experiment_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("experiment_run.id"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project.id"))
    provider: Mapped[str] = mapped_column(Text)
    model_id: Mapped[str] = mapped_column(Text)
    is_hosted: Mapped[bool] = mapped_column(Boolean)
    attempt_no: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1")
    outcome: Mapped[str] = mapped_column(Text)
    failure_kind: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class FieldScore(Base):
    """Recomputable from model_call + gold. Written by the evaluation module, not by research/."""

    __tablename__ = "field_score"
    __table_args__ = (
        UniqueConstraint(
            "model_call_id",
            "field_name",
            "line_key",
            "scoring_version",
            name="uq_field_score_call_field_line_version",
        ),
        CheckConstraint(
            _in(
                "error_category",
                (
                    "none",
                    "missing",
                    "incorrect",
                    "wrong_field",
                    "hallucinated",
                    "invalid_json",
                    "infra_failure",
                ),
            ),
            name="error_category",
        ),
    )

    id: Mapped[uuid.UUID] = _pk()
    model_call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_call.id"))
    field_name: Mapped[str] = mapped_column(Text)
    line_key: Mapped[str] = mapped_column(Text, default="", server_default="")
    match_method: Mapped[str | None] = mapped_column(Text)
    predicted_raw: Mapped[str | None] = mapped_column(Text)
    predicted_normalized: Mapped[str | None] = mapped_column(Text)
    expected_normalized: Mapped[str | None] = mapped_column(Text)
    grounded: Mapped[bool | None] = mapped_column(Boolean)
    is_correct: Mapped[bool] = mapped_column(Boolean)
    error_category: Mapped[str] = mapped_column(Text)
    scoring_version: Mapped[str] = mapped_column(Text)
    scoring_sha256: Mapped[str | None] = mapped_column(String(64))


class AnalysisRun(Base):
    __tablename__ = "analysis_run"
    __table_args__ = (CheckConstraint(_in("variant", ("ALL", "EXCL_INFRA")), name="variant"),)

    id: Mapped[uuid.UUID] = _pk()
    experiment_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiment_run.id"))
    analysis_plan_sha256: Mapped[str] = mapped_column(String(64))
    scoring_version: Mapped[str] = mapped_column(Text)
    bootstrap_seed: Mapped[int] = mapped_column(BigInteger)
    bootstrap_resamples: Mapped[int] = mapped_column(Integer)
    code_commit: Mapped[str | None] = mapped_column(Text)
    variant: Mapped[str] = mapped_column(Text, default="ALL", server_default="ALL")
    export_manifest: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _ts()


# llm_call_ledger.project_id references the product table `project`: importing this module on
# its own (CLI, Celery worker, analysis) must still configure complete metadata, otherwise
# mapper configuration fails with NoReferencedTableError. qurylys.db.models imports this
# module at its end, so the cycle resolves in either import order.
import qurylys.db.models  # noqa: E402, F401
