"""DB implementation of the LedgerWriter protocol (inference/base.py).

Each record is committed in its own short transaction so that the cost of an attempt is
durable even if the surrounding call or run later fails (BP-09 A4: orphans still count).
"""

import uuid
from decimal import Decimal

from sqlalchemy import func, text, update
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
    config = entry.config.model_dump(mode="json")
    if entry.output_mode is not None:
        config["output_mode"] = dict(entry.output_mode)
    if entry.provider_response is not None:
        config["provider_response"] = dict(entry.provider_response)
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
        config=config,
    )


def lock_budget(session: Session) -> None:
    """Take the transaction-scoped budget lock. EVERY write that changes spend or reservations
    (reserve, settle = ledger row + release, expiry conversion) holds it until commit, so a
    reserve() never reads between a spend and the release of its reservation."""
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": BUDGET_LOCK_KEY})


def release_in_session(session: Session, reservation_id: uuid.UUID) -> None:
    session.execute(
        update(LlmBudgetReservation)
        .where(
            LlmBudgetReservation.id == reservation_id,
            LlmBudgetReservation.released_at.is_(None),
        )
        .values(released_at=func.now())
    )


def spend_snapshot(session: Session) -> tuple[Decimal, Decimal]:
    """(ledger spend, open reservations) from ONE statement = one snapshot, no gap/double count
    between the two. Open = not released; an expired unreleased hold is never ignored (it is
    converted into a ledger charge by `charge_expired_reservations` under the lock)."""
    row = session.execute(
        text(
            "SELECT (SELECT coalesce(sum(cost_usd), 0) FROM llm_call_ledger WHERE is_hosted), "
            "(SELECT coalesce(sum(estimate_usd), 0) FROM llm_budget_reservation "
            "WHERE released_at IS NULL)"
        )
    ).one()
    return Decimal(row[0]), Decimal(row[1])


def charge_expired_reservations(session: Session) -> int:
    """Convert expired, never-released holds into pessimistic ledger charges (caller holds the
    budget lock). The worker that made them may have died after a paid request was sent."""
    res = session.execute(
        text(
            """
            WITH expired AS (
                UPDATE llm_budget_reservation SET released_at = now()
                WHERE released_at IS NULL AND expires_at <= now()
                RETURNING purpose, estimate_usd, provider, model_id
            )
            INSERT INTO llm_call_ledger (id, purpose, provider, model_id, is_hosted, attempt_no,
                outcome, failure_kind, error, cost_usd, config)
            SELECT gen_random_uuid(),
                   CASE WHEN purpose IN ('extraction', 'research', 'chat', 'embedding')
                        THEN purpose ELSE 'other' END,
                   coalesce(provider, 'unknown'), coalesce(model_id, 'unknown'), true, 1,
                   'infra_failure', 'infra',
                   'reservation expired unreleased: charged pessimistically (possibly billed)',
                   least(estimate_usd, 9999.999999), '{}'::jsonb
            FROM expired
            """
        )
    )
    return int(getattr(res, "rowcount", 0) or 0)


class DbLedgerWriter:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def record(self, entry: LedgerEntry) -> None:
        with self._sf.begin() as session:
            if entry.is_hosted:
                lock_budget(session)
            session.add(ledger_row(entry))

    def record_and_release(self, entry: LedgerEntry, reservation_id: uuid.UUID) -> None:
        """Atomic settlement (#1, #4): the actual spend and the release of its reservation
        commit together under the budget lock. If this raises, NOTHING changed: the hold stays
        (conservative) until it expires into a ledger charge."""
        with self._sf.begin() as session:
            lock_budget(session)
            session.add(ledger_row(entry))
            session.flush()
            release_in_session(session, reservation_id)

    def hosted_spend_usd(self) -> Decimal:
        """Hosted spend: ledger + open reservations (one snapshot), whatever the purpose."""
        with self._sf() as session:
            spent, reserved = spend_snapshot(session)
        return spent + reserved

    # --- cross-process reservations (BudgetGuard uses these when the ledger provides them) ---

    def reserve(
        self,
        purpose: str,
        estimate_usd: Decimal,
        budget_usd: Decimal,
        *,
        provider: str | None = None,
        model_id: str | None = None,
        ttl_s: float = DEFAULT_RESERVATION_TTL_S,
    ) -> uuid.UUID:
        """Durably reserve `estimate_usd` against the cap or raise BudgetExceededError.

        One short transaction under the budget lock: expired holds are first converted into
        ledger charges, then spend + open reservations + estimate is compared with the cap and
        the reservation row is inserted and committed.
        """
        refusal: str | None = None
        with self._sf.begin() as s:
            lock_budget(s)
            charge_expired_reservations(s)  # committed even when this reserve is refused
            spent, reserved = spend_snapshot(s)
            if spent + reserved + estimate_usd > budget_usd:
                refusal = (
                    f"hosted budget exceeded: spent {spent} + reserved {reserved} + "
                    f"estimate {estimate_usd} > cap {budget_usd} USD"
                )
                row = None
            else:
                row = LlmBudgetReservation(
                    purpose=purpose,
                    estimate_usd=estimate_usd,
                    expires_at=func.now() + func.make_interval(0, 0, 0, 0, 0, 0, ttl_s),
                    provider=provider,
                    model_id=model_id,
                )
                s.add(row)
                s.flush()
                return row.id
        raise BudgetExceededError(refusal or "hosted budget exceeded")

    def release(self, reservation_id: uuid.UUID) -> None:
        """Release a reservation without recording spend (idempotent): only for calls that
        provably made no request. Spend-bearing paths use `record_and_release`."""
        with self._sf.begin() as s:
            lock_budget(s)
            release_in_session(s, reservation_id)
