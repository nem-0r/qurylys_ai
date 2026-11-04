"""Transport-neutral error type shared by domain services and the HTTP layer.

Domain services (documents, validation, agents) raise :class:`ApiProblem` to signal an
RFC 9457 problem; ``api/errors.py`` turns it into a ``problem+json`` response. It lives in ``core``
so that domain code never has to import ``qurylys.api`` (docs/SYSTEM_ARCHITECTURE.md, rule 1).
"""

from typing import Any


class ApiProblem(Exception):
    def __init__(
        self,
        status: int,
        slug: str,
        title: str,
        detail: str | None = None,
        **extra: Any,
    ) -> None:
        super().__init__(title)
        self.status = status
        self.slug = slug
        self.title = title
        self.detail = detail
        self.extra = extra
