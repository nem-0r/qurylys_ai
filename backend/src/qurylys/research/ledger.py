"""DB implementation of the LedgerWriter protocol (inference/base.py).

Each record is committed in its own short transaction so that the cost of an attempt is
durable even if the surrounding call or run later fails (BP-09 A4: orphans still count).
"""

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import LlmCallLedger
from qurylys.inference.base import LedgerEntry


def _uuid(value: str | None) -> uuid.UUID | None:
    return uuid.UUID(value) if value else None


def ledger_row(entry: LedgerEntry) -> LlmCallLedger:
    """ORM row for one attempt; the research runner adds it inside its own transactions."""
    return LlmCallLedger(
        purpose=entry.purpose.value,
        model_call_id=_uuid(entry.model_call_id),
        experiment_run_id=_uuid(entry.experiment_run_id),
        project_id=_uuid(entry.project_id),
        provider=entry.config.provider,
        model_id=entry.config.model_id,
        is_hosted=entry.is_hosted,
        attempt_no=entry.attempt_no,
        outcome=entry.outcome,
        failure_kind=entry.failure_kind.value if entry.failure_kind else None,
        error=entry.error,
        input_tokens=entry.input_tokens,
        output_tokens=entry.output_tokens,
        cost_usd=entry.cost_usd,
        latency_ms=entry.latency_ms,
        config=entry.config.model_dump(mode="json"),
    )


class DbLedgerWriter:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def record(self, entry: LedgerEntry) -> None:
        with self._sf.begin() as session:
            session.add(ledger_row(entry))

    def hosted_spend_usd(self) -> Decimal:
        """Sum of cost over ALL hosted attempts, whatever their purpose."""
        with self._sf() as session:
            total = session.scalar(
                select(func.coalesce(func.sum(LlmCallLedger.cost_usd), 0)).where(
                    LlmCallLedger.is_hosted.is_(True)
                )
            )
        return Decimal(total or 0)
