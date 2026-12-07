"""Fixtures for tests that run against real PostgreSQL and Redis.

Start the services with ``docker compose up -d db redis``. The suite migrates the
``artfary_test`` database to head once per session and truncates every table before
each test.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
import redis
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from artfary.api.app import create_app
from artfary.config import Settings
from artfary.db.base import Base
from artfary.db.session import make_engine

TEST_DATABASE_URL = os.environ.get(
    "ARTFARY_TEST_DATABASE_URL",
    "postgresql+psycopg://artfary:artfary@localhost:55432/artfary_test",
)
TEST_REDIS_URL = os.environ.get("ARTFARY_TEST_REDIS_URL", "redis://localhost:56379/15")
ADMIN_KEY = "test-admin-key"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/integration/" in str(item.fspath):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        environment="test",
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        admin_api_key=ADMIN_KEY,
        db_pool_size=5,
    )


@pytest.fixture(scope="session")
def engine(settings: Settings) -> Iterator[Engine]:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(config, "head")
    engine = make_engine(settings.database_url, pool_size=5)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture(scope="session")
def redis_client(settings: Settings) -> redis.Redis:
    return redis.Redis.from_url(settings.redis_url)


@pytest.fixture(autouse=True)
def clean_state(engine: Engine, redis_client: redis.Redis) -> Iterator[None]:
    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    redis_client.flushdb()
    yield


@pytest.fixture
def session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as session:
        yield session


@pytest.fixture
def client(
    settings: Settings, session_factory: sessionmaker[Session], redis_client: redis.Redis
) -> Iterator[TestClient]:
    app = create_app(settings, session_factory=session_factory, redis_client=redis_client)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def admin() -> dict[str, str]:
    return {"X-Api-Key": ADMIN_KEY}
