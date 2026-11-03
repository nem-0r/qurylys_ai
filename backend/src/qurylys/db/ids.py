"""UUIDv7 generation (D1). Stdlib uuid lacks v7 on Python 3.12."""

import uuid

import uuid_utils


def new_id() -> uuid.UUID:
    """Return a time-ordered UUIDv7 as a stdlib UUID."""
    return uuid.UUID(bytes=uuid_utils.uuid7().bytes)
