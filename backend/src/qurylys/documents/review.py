"""Append-only field review (BP-04). Reviews never modify the prediction."""

import re
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qurylys.core.errors import ApiProblem
from qurylys.db.audit import append_event
from qurylys.db.ids import new_id
from qurylys.db.models import Document, ExtractedField, ExtractionRun, FieldReview
from qurylys.db.project_inputs import lock_project_inputs

MAX_DECIMAL_INPUT_CHARS = 64
MAX_DECIMAL_DIGITS = 28
MAX_DECIMAL_ADJUSTED = 30  # |10^n| bound: 1e30 is far beyond any contract amount
MAX_DECIMAL_SCALE = 12


def _bounded_decimal(raw: str) -> Decimal:
    """Parse a decimal with every dimension bounded BEFORE it is ever expanded to text.

    `Decimal("1e1000000000")` parses instantly but `format(x, "f")` would allocate a gigabyte.
    """
    if len(raw) > MAX_DECIMAL_INPUT_CHARS:
        raise InvalidOperation
    number = Decimal(raw)
    if not number.is_finite():
        raise InvalidOperation
    sign, digits, exponent = number.as_tuple()
    del sign
    if not isinstance(exponent, int) or len(digits) > MAX_DECIMAL_DIGITS:
        raise InvalidOperation
    if number != 0 and abs(number.adjusted()) > MAX_DECIMAL_ADJUSTED:
        raise InvalidOperation
    if exponent < -MAX_DECIMAL_SCALE or exponent > MAX_DECIMAL_ADJUSTED:
        raise InvalidOperation
    return number


def normalize_correction(value_type: str, value: str) -> str:
    """Validate a corrected value against the field type; return its canonical form."""
    if not value:
        raise ApiProblem(
            422, "validation-error", "Validation error", "Corrected value must not be empty"
        )
    try:
        if value_type == "decimal":
            number = _bounded_decimal(re.sub(r"[\s\u00a0]", "", value).replace(",", "."))
            return format(number, "f")
        if value_type == "date":
            return date.fromisoformat(value).isoformat()
    except (InvalidOperation, ValueError) as exc:
        raise ApiProblem(
            422, "validation-error", "Validation error", f"Value is not a valid {value_type}"
        ) from exc
    if value_type == "currency":
        code = value.upper()
        if not re.fullmatch(r"[A-Z]{3}", code):
            raise ApiProblem(
                422, "validation-error", "Validation error", "Currency must be a 3-letter code"
            )
        return code
    return value


def get_field_for_document(
    session: Session, document_id: uuid.UUID, field_id: uuid.UUID
) -> ExtractedField:
    field = session.scalar(
        select(ExtractedField)
        .join(ExtractionRun, ExtractionRun.id == ExtractedField.extraction_run_id)
        .where(ExtractedField.id == field_id, ExtractionRun.document_id == document_id)
    )
    if field is None:
        raise ApiProblem(404, "not-found", "Field not found")
    return field


def latest_review(session: Session, document_id: uuid.UUID, field_name: str) -> FieldReview | None:
    return session.scalar(
        select(FieldReview)
        .where(FieldReview.document_id == document_id, FieldReview.field_name == field_name)
        .order_by(FieldReview.seq.desc())
        .limit(1)
    )


def add_review(
    session: Session,
    field: ExtractedField,
    document_id: uuid.UUID,
    *,
    action: str,
    value: str | None,
    reason_code: str | None,
    comment: str | None,
    reviewer: str,
    expected_seq: int,
    commit: bool = True,
) -> tuple[FieldReview, bool]:
    """Return (review, created).

    `expected_seq` is the latest seq the client saw for (document, field_name), 0 if none.
    A mismatch is 409 and nothing is written. Re-approving an approved value is a no-op.

    With ``commit=False`` the review is only flushed (inside a savepoint) so the caller can make
    further changes and commit everything in one transaction; the caller owns commit/rollback.
    """
    project_id = session.get_one(Document, document_id).project_id
    lock_project_inputs(session, project_id)
    latest = latest_review(session, document_id, field.field_name)
    latest_seq = latest.seq if latest else 0
    if expected_seq != latest_seq:
        raise ApiProblem(
            409,
            "review-conflict",
            "Review conflict",
            "The field was reviewed since you loaded it",
            latest_seq=latest_seq,
        )
    corrected: str | None = None
    if action == "correct":
        if value is None:
            raise ApiProblem(
                422,
                "validation-error",
                "Validation error",
                "`value` is required for action=correct",
            )
        if reason_code is None:
            raise ApiProblem(
                422,
                "validation-error",
                "Validation error",
                "`reason_code` is required for action=correct",
            )
        corrected = normalize_correction(field.value_type, value)
        if _same(field.value_type, corrected, effective_value(field, latest)):
            raise ApiProblem(
                422, "no-change", "No change", "Corrected value equals the current value"
            )
        resulting: str | None = corrected
    elif action == "approve":
        # Approve confirms the value that is current NOW (a human correction included); it never
        # substitutes the extracted prediction for it. Only with no review yet, or after a
        # reject, is the prediction the thing being approved.
        if latest is None or latest.action == "reject":
            resulting = field.normalized_value
        else:
            resulting = latest.resulting_value
            if latest.action == "approve" and latest.extracted_field_id == field.id:
                return latest, False  # nothing new to record: idempotent
    else:  # reject
        resulting = None
    review = FieldReview(
        id=new_id(),
        document_id=document_id,
        field_name=field.field_name,
        seq=latest_seq + 1,
        extracted_field_id=field.id,
        action=action,
        corrected_value=corrected,
        resulting_value=resulting,
        reason_code=reason_code,
        comment=comment,
        reviewer=reviewer,
    )
    session.add(review)
    append_event(
        session,
        project_id=session.get_one(Document, document_id).project_id,
        document_id=document_id,
        event_type="field.reviewed",
        payload={"review_id": str(review.id), "field_id": str(field.id), "action": action},
    )
    try:
        if commit:
            session.commit()
        else:
            with session.begin_nested():
                session.flush()
    except IntegrityError as exc:  # concurrent review took this seq
        if commit:
            session.rollback()
        raise ApiProblem(409, "review-conflict", "Review conflict", "Concurrent review") from exc
    session.refresh(review)
    return review, True


def effective_value(field: ExtractedField, latest: FieldReview | None) -> str | None:
    """Value shown as current for `field` given the latest review of its identity."""
    if latest is None:
        return field.normalized_value
    return latest.resulting_value


def present(value_type: str, value: str | None) -> str | None:
    """API form of a value: decimals (money) always carry scale 2."""
    if value is None or value_type != "decimal":
        return value
    try:
        return format(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")
    except InvalidOperation:
        return value


def _same(value_type: str, a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a == b
    if value_type == "decimal":
        try:
            return Decimal(a) == Decimal(b)
        except InvalidOperation:
            return False
    return a == b
