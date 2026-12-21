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

    # Documents (Phase 2)
    storage_backend: str = "local"            # local | s3
    storage_dir: str = "./var/storage"
    storage_encryption_key: str = "dev-only-storage-key-change-me-0123456789"
    s3_bucket: str | None = None
    s3_kms_key_id: str | None = None
    max_upload_mb: int = 25
    max_zip_entries: int = 200
    max_zip_uncompressed_mb: int = 250
    scanner: str = "builtin"                  # builtin | clamav  (production requires clamav)
    clamd_socket: str | None = None
    process_inline: bool = True               # False: a separate worker (python -m app.worker) processes the queue
    llm_provider: str = "none"                # none | anthropic
    llm_model: str = "claude-opus-5-5"
    file_url_seconds: int = 300
    # Phase 6: the worker checks monitored GOV.UK sources this often when enabled.
    # The host www.gov.uk must be reachable from the worker.
    regulatory_monitor_enabled: bool = False
    # Phase 7: billing. Card payments are off until both Stripe secrets are set (server-side only).
    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    app_base_url: str = "http://localhost:3000"
    trial_plan_code: str = "starter"
    regulatory_monitor_interval_seconds: int = 86400

    # Phase 8 hardening
    require_mfa_for_admins: bool = False      # production refuses to start unless True
    mfa_required_roles: str = ("platform_super_admin,platform_support_admin,regulatory_admin,"
                               "denomination_admin,regional_admin")
    field_encryption_key: str = "dev-only-field-key-change-me-0123456789"
    redis_url: str | None = None              # shared rate limits; required in production
    refresh_cookie_name: str = "ss_refresh"
    refresh_token_in_body: bool = False       # True only for non-browser API clients in development
    cors_origins: str = "http://localhost:3000"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production and s.jwt_secret.startswith("dev-only"):
        raise RuntimeError("JWT_SECRET must be set in production")
    if s.is_production and s.storage_encryption_key.startswith("dev-only"):
        raise RuntimeError("STORAGE_ENCRYPTION_KEY must be set in production")
    if s.is_production and s.field_encryption_key.startswith("dev-only"):
        raise RuntimeError("FIELD_ENCRYPTION_KEY must be set in production")
    if s.is_production and not s.require_mfa_for_admins:
        raise RuntimeError("Production requires REQUIRE_MFA_FOR_ADMINS=true")
    if s.is_production and not s.redis_url:
        raise RuntimeError("Production requires REDIS_URL so rate limits are shared between API instances")
    if s.is_production and s.scanner != "clamav":
        raise RuntimeError("Production requires SCANNER=clamav; the built-in scanner is for development only")
    return s
