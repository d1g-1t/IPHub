class DomainError(Exception):
    code = "domain_error"
    http_status = 422

    def __init__(self, message: str, *, basis: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.basis = basis


class ValidationFailed(DomainError):
    code = "validation_failed"


class TransitionNotAllowed(DomainError):
    code = "transition_not_allowed"
    http_status = 409


class DeadlineMissed(DomainError):
    code = "deadline_missed"


class Conflict(DomainError):
    code = "conflict"
    http_status = 409


class NotFound(DomainError):
    code = "not_found"
    http_status = 404


class AuthError(DomainError):
    code = "auth_error"
    http_status = 401


class Forbidden(DomainError):
    code = "forbidden"
    http_status = 403
