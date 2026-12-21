"""Application configuration. All secrets come from the environment."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    # Branding is configuration, not code.
    product_name: str = "SanctumSure"
    product_tagline: str = "Simplifying Church Charity Registration, Governance and Annual Compliance."

    environment: str = "development"  # development | test | staging | production

    # Owner URL runs migrations; app URL is the low-privilege role subject to RLS.
    database_owner_url: str = "postgresql+psycopg://sanctumsure_owner:devowner@localhost:5432/sanctumsure"
    database_url: str = "postgresql+psycopg://sanctumsure_app:devapp@localhost:5432/sanctumsure"

    jwt_secret: str = "dev-only-change-me-dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    invitation_days: int = 14

    max_failed_logins: int = 5
    lockout_minutes: int = 15
    login_rate_limit_per_minute: int = 10

    require_mfa_for_admins: bool = False  # set True in production
    cors_origins: str = "http://localhost:3000"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production and s.jwt_secret.startswith("dev-only"):
        raise RuntimeError("JWT_SECRET must be set in production")
    return s
