"""Runtime settings, read from ``ARTFARY_*`` environment variables."""

from __future__ import annotations

from functools import cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARTFARY_", env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+psycopg://artfary:artfary@localhost:55432/artfary"
    redis_url: str = "redis://localhost:56379/0"
    admin_api_key: str = Field(default="dev-admin-key", min_length=8)
    db_pool_size: int = 10
    db_statement_timeout_ms: int = 15_000
    page_size_max: int = 100


@cache
def get_settings() -> Settings:
    return Settings()
