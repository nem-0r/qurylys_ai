"""Domain errors of the research module. The API maps them to problem+json."""


class ResearchError(Exception):
    """Base error. `slug` becomes the problem type; `status` the suggested HTTP status."""

    slug = "research-error"
    status = 409

    def __init__(self, message: str, *, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []

    def __str__(self) -> str:
        return f"{self.message}: {'; '.join(self.details)}" if self.details else self.message


class NotFoundError(ResearchError):
    slug = "not-found"
    status = 404


class DatasetImportError(ResearchError):
    slug = "dataset-import-invalid"
    status = 422


class DatasetValidationError(ResearchError):
    slug = "dataset-validation-failed"
    status = 422


class FreezeError(ResearchError):
    slug = "freeze-refused"
    status = 409


class FrozenConfigError(ResearchError):
    slug = "config-frozen"
    status = 409


class RunRefusedError(ResearchError):
    slug = "run-refused"
    status = 409


class InvalidTransitionError(ResearchError):
    slug = "invalid-run-transition"
    status = 409


class ModelIdentityError(ResearchError):
    """The model actually served differs from the frozen identity (digest). Nothing was sent."""

    slug = "model-identity-mismatch"
    status = 409
