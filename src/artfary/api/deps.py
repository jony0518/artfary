from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from artfary.config import Settings
from artfary.services.errors import ServiceError


class Unauthorized(ServiceError):
    code = "unauthorized"


class PreconditionRequired(ServiceError):
    code = "precondition_required"


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_session(request: Request) -> Iterator[Session]:
    """One session per request: commit if the handler returns, roll back if it raises."""
    session: Session = request.app.state.session_factory()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def require_admin(
    settings: Annotated[Settings, Depends(get_settings_dep)],
    x_api_key: Annotated[str | None, Header()] = None,
) -> None:
    if x_api_key is None or not hmac.compare_digest(x_api_key, settings.admin_api_key):
        raise Unauthorized("admin API key required")


def parse_if_match(if_match: str | None) -> int:
    """Parse ``If-Match: "<version>"`` (quotes optional)."""
    if if_match is None:
        raise PreconditionRequired("If-Match header with the listing version is required")
    value = if_match.strip()
    if value.startswith("W/"):
        value = value[2:]
    value = value.strip('"')
    try:
        return int(value)
    except ValueError:
        raise PreconditionRequired(f"If-Match must be a version number, got {if_match!r}") from None


SessionDep = Annotated[Session, Depends(get_session)]
AdminDep = Annotated[None, Depends(require_admin)]
