"""Opaque cursor pagination over (created_at, id), newest first."""

import base64
import binascii
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import Query
from sqlalchemy import Select, tuple_
from sqlalchemy.orm import InstrumentedAttribute, Session

from qurylys.api.errors import ApiProblem

Limit = Annotated[int, Query(ge=1, le=200)]
Cursor = Annotated[str | None, Query()]


def encode_cursor(created_at: datetime, id_: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{id_}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        ts, _, id_ = raw.partition("|")
        return datetime.fromisoformat(ts), uuid.UUID(id_)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ApiProblem(
            400, "invalid-cursor", "Invalid cursor", "Malformed pagination cursor"
        ) from exc


def paginate[T](
    session: Session,
    stmt: Select[T],
    created_at: InstrumentedAttribute[datetime],
    id_: InstrumentedAttribute[uuid.UUID],
    limit: int,
    cursor: str | None,
) -> tuple[list[T], str | None]:
    if cursor:
        c_ts, c_id = decode_cursor(cursor)
        stmt = stmt.where(tuple_(created_at, id_) < tuple_(c_ts, c_id))
    rows = list(session.scalars(stmt.order_by(created_at.desc(), id_.desc()).limit(limit + 1)))
    next_cursor: str | None = None
    if len(rows) > limit:
        rows = rows[:limit]
        last: Any = rows[-1]
        next_cursor = encode_cursor(last.created_at, last.id)
    return rows, next_cursor
