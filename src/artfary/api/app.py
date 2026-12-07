"""Application factory. ``uvicorn artfary.api.main:app`` serves the default instance."""

from __future__ import annotations

import redis
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from artfary import __version__
from artfary.api.errors import install_error_handlers
from artfary.api.routers import admin, catalog, health
from artfary.config import Settings, get_settings
from artfary.db.session import make_engine


def create_app(
    settings: Settings | None = None,
    *,
    session_factory: sessionmaker[Session] | None = None,
    redis_client: redis.Redis | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="Artfary", version=__version__)
    app.state.settings = settings
    app.state.session_factory = session_factory or sessionmaker(
        bind=make_engine(
            settings.database_url,
            pool_size=settings.db_pool_size,
            statement_timeout_ms=settings.db_statement_timeout_ms,
        ),
        expire_on_commit=False,
    )
    app.state.redis = redis_client or redis.Redis.from_url(settings.redis_url)

    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(catalog.router)
    app.include_router(admin.router)
    return app

