"""Shared conservative research retry/claim policy (not an HTTP wall-clock deadline)."""

import math

DEFAULT_LEASE_S = 1900.0
INVOCATION_MARGIN_S = 60.0
MAX_ATTEMPTS = 3  # preregistered D21; never silently rewrite a frozen retry policy


def validate_lease(lease_s: float) -> None:
    try:
        valid = (
            not isinstance(lease_s, bool)
            and isinstance(lease_s, int | float)
            and math.isfinite(lease_s)
            and lease_s >= DEFAULT_LEASE_S
        )
    except (ValueError, OverflowError):
        valid = False
    if not valid:
        raise ValueError(f"claim lease must be finite and at least {DEFAULT_LEASE_S} seconds")
