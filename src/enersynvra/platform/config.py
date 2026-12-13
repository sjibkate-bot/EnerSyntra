"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # The app connects as a non-owner role so row-level security always applies.
    database_url: str = os.environ.get(
        "ENERSYNVRA_DATABASE_URL", "postgresql+psycopg://enersynvra_app:enersynvra_app@localhost:5432/enersynvra"
    )
    # Owner connection, used only for migrations and seeding.
    admin_database_url: str = os.environ.get(
        "ENERSYNVRA_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/enersynvra"
    )
    jwt_secret: str = os.environ.get("ENERSYNVRA_JWT_SECRET", "dev-only-change-me-in-production-0123456789")
    jwt_ttl_minutes: int = int(os.environ.get("ENERSYNVRA_JWT_TTL_MINUTES", "480"))
    cors_origins: tuple[str, ...] = tuple(
        o for o in os.environ.get("ENERSYNVRA_CORS_ORIGINS", "http://localhost:5173").split(",") if o
    )


settings = Settings()
