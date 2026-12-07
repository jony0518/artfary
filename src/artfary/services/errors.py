"""Service-level errors. The API layer maps each class to one HTTP status."""

from __future__ import annotations


class ServiceError(Exception):
    code = "error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFound(ServiceError):
    code = "not_found"

    def __init__(self, resource: str, key: object) -> None:
        super().__init__(f"{resource} {key} not found")
        self.resource = resource


class Conflict(ServiceError):
    code = "conflict"


class PreconditionFailed(ServiceError):
    """The client's If-Match version no longer matches."""

    code = "precondition_failed"


class InvalidRequest(ServiceError):
    code = "invalid"
