"""Serialize validation publication with changes to its project inputs."""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session


def lock_project_inputs(session: Session, project_id: uuid.UUID) -> None:
    """Hold through commit/rollback, including commit=False review callers.

    Acquire after any validation lock and before job/document row locks or input
    mutations. Evaluation stays outside this guard; the final snapshot and result
    publication share it with uploads, reviews and extraction publication.
    """
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"validation-inputs:{project_id}"},
    )
