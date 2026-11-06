"""Immutable user-defined checklist versions, report snapshots and review decisions."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from qurylys.db.ids import new_id
from qurylys.db.session import Base


class PackageTemplate(Base):
    __tablename__ = "package_template"
    __table_args__ = (
        UniqueConstraint("project_id", "name", "version", name="uq_package_template_version"),
        CheckConstraint("version > 0", name="version"),
        Index("ix_package_template_project", "project_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"))
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("package_template.id"))
    source: Mapped[str | None] = mapped_column(Text)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PackageRun(Base):
    __tablename__ = "package_run"
    __table_args__ = (
        CheckConstraint("status IN ('completed','partial','failed')", name="status"),
        Index("ix_package_run_project", "project_id", "created_at", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project.id"))
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("package_template.id"))
    status: Mapped[str] = mapped_column(Text)
    classifier_version: Mapped[str] = mapped_column(Text)
    report: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PackageDecision(Base):
    __tablename__ = "package_decision"
    __table_args__ = (
        UniqueConstraint("run_id", "row_id", "seq", name="uq_package_decision_seq"),
        CheckConstraint("seq > 0", name="seq"),
        CheckConstraint("action IN ('confirm','reclassify','dismiss')", name="action"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("package_run.id"))
    row_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    seq: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(Text)
    classification: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
