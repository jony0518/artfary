"""Maps service errors to HTTP responses with one JSON error shape."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from artfary.api.deps import PreconditionRequired, Unauthorized
from artfary.services.errors import (
    Conflict,
    InvalidRequest,
    NotFound,
    PreconditionFailed,
    ServiceError,
)

STATUS_BY_ERROR: dict[type[ServiceError], int] = {
    NotFound: 404,
    Conflict: 409,
    PreconditionFailed: 412,
    PreconditionRequired: 428,
    InvalidRequest: 422,
    Unauthorized: 401,
}


def error_body(code: str, message: str) -> dict[str, dict[str, str]]:
    return {"error": {"code": code, "message": message}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ServiceError)
    async def _service_error(_request: Request, exc: ServiceError) -> JSONResponse:
        status = next(
            (code for cls, code in STATUS_BY_ERROR.items() if isinstance(exc, cls)), 400
        )
        return JSONResponse(status_code=status, content=error_body(exc.code, exc.message))
