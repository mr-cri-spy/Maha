"""Application settings loaded from environment variables.

Per Settings/Database/Deployment spec §3-§5: centralized configuration,
environment-specific, production secrets from a secret manager, and only
public configuration exposed to the frontend.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "staging", "production"]


class Settings(BaseSettings):
    """Runtime configuration for the MAHA backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "MAHA"
    environment: Environment = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    api_port: int = 8000

    # Security
    # In production, set this to an explicit comma-separated allowlist.
    cors_origins: str = "http://localhost:3000"
    # Cryptographic secret. MUST be overridden via env/secret manager in any
    # non-local environment; never committed.
    secret_key: str = "change-me-in-production"
    # Comma-separated sentry DSN (empty disables).
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = Field(default=0.1, ge=0.0, le=1.0)

    # Database
    database_url: str = "postgresql+psycopg://maha:maha@localhost:5432/maha"
    database_pool_size: int = 10
    database_max_overflow: int = 20
    database_connect_timeout: int = 5

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Celery
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    # Run Phase 5 jobs inline in the API process (no broker). Used by tests and
    # by the API dev posture; the production worker service runs them for real.
    celery_task_always_eager: bool = False

    # Rate limiting
    rate_limit_general_per_minute: int = 60

    # AI providers (populated by later phases; keys stay server-side only)
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    google_api_key: str = ""
    # Default provider/model for employees that do not override them
    # (O-P4-PROVIDERS: OpenAI is the first production provider).
    ai_default_provider: str = "openai"
    ai_default_model: str = "gpt-4o-mini"
    # Organization-wide daily AI budget ceiling (review decision 1); serves as
    # the default for organizations without an explicit value.
    ai_default_org_daily_budget_usd: float = 25.0

    # Storage
    object_store_endpoint: str = ""
    object_store_bucket: str = "maha"
    object_store_access_key: str = ""
    object_store_secret_key: str = ""
    # Phase 6 Knowledge Engine (O-P6-STORE / O-P6-MODEL defaults).
    knowledge_storage_root: str = "./data/knowledge"
    ai_embed_model: str = "text-embedding-3-small"
    ai_embed_dimensions: int = 1536
    ai_embed_batch_size: int = 128

    # Auth (Phase 2; Supabase is the recommended MVP provider per Tech Stack §11)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    # Access-token verification (Project Settings -> API -> JWT secret). Never
    # public; the backend verifies HS256 signatures of Supabase-issued JWTs.
    supabase_jwt_secret: str = ""
    # Issuer is "<supabase_url>/auth/v1" (e.g. https://<ref>.supabase.co/auth/v1).
    supabase_jwt_issuer: str = ""
    # Supabase sets aud="authenticated" on user access tokens.
    supabase_jwt_audience: str = "authenticated"
    # Allowed clock skew (seconds) when verifying exp/iat.
    auth_jwt_leeway_seconds: int = Field(default=30, ge=0, le=3600)

    # Email (Install §15: Resend / SendGrid / SES)
    email_provider: str = ""
    resend_api_key: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        """Return the CORS allowlist as a list, ignoring empties."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def sentry_enabled(self) -> bool:
        return bool(self.sentry_dsn)


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
