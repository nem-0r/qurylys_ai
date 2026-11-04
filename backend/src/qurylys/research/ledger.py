"""DB implementation of the LedgerWriter protocol (inference/base.py).

Each record is committed in its own short transaction so that the cost of an attempt is
durable even if the surrounding call or run later fails (BP-09 A4: orphans still count).
"""

import uuid
from decimal import Decimal

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from qurylys.db.research_models import LlmBudgetReservation, LlmCallLedger
from qurylys.inference.base import BudgetExceededError, LedgerEntry

# Single advisory-lock key serialising every hosted-budget reservation across processes.
BUDGET_LOCK_KEY = 0x51555259_4C595321  # "QURYLYS!"
DEFAULT_RESERVATION_TTL_S = 1900.0  # > celery task_time_limit; a crashed caller's hold expires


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

    # --- cross-process reservations (BudgetGuard uses these when the ledger provides them) ---

    def reserve(
        self,
        purpose: str,
        estimate_usd: Decimal,
        budget_usd: Decimal,
        *,
        ttl_s: float = DEFAULT_RESERVATION_TTL_S,
    ) -> uuid.UUID:
        """Durably reserve `estimate_usd` against the cap or raise BudgetExceededError.

        One short transaction: a transaction-scoped advisory lock serialises all processes,
        then spend + open (unreleased, unexpired) reservations + estimate is compared with the
        cap before the reservation row is inserted and committed.
        """
        with self._sf.begin() as s:
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": BUDGET_LOCK_KEY})
            spent = Decimal(
                s.scalar(
                    select(func.coalesce(func.sum(LlmCallLedger.cost_usd), 0)).where(
                        LlmCallLedger.is_hosted.is_(True)
                    )
                )
                or 0
            )
            reserved = Decimal(
                s.scalar(
                    select(func.coalesce(func.sum(LlmBudgetReservation.estimate_usd), 0)).where(
                        LlmBudgetReservation.released_at.is_(None),
                        LlmBudgetReservation.expires_at > func.now(),
                    )
                )
                or 0
            )
            if spent + reserved + estimate_usd > budget_usd:
                raise BudgetExceededError(
                    f"hosted budget exceeded: spent {spent} + reserved {reserved} + "
                    f"estimate {estimate_usd} > cap {budget_usd} USD"
                )
            row = LlmBudgetReservation(
                purpose=purpose,
                estimate_usd=estimate_usd,
                expires_at=func.now() + func.make_interval(0, 0, 0, 0, 0, 0, ttl_s),
            )
            s.add(row)
            s.flush()
            return row.id

    def release(self, reservation_id: uuid.UUID) -> None:
        """Release a reservation (idempotent). Call AFTER the ledger row is recorded."""
        with self._sf.begin() as s:
            s.execute(
                update(LlmBudgetReservation)
                .where(
                    LlmBudgetReservation.id == reservation_id,
                    LlmBudgetReservation.released_at.is_(None),
                )
                .values(released_at=func.now())
            )
