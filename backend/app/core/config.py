from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    cors_origins: str = ""

    firebase_project_id: str = ""
    firebase_service_account_b64: str = ""


    # Phase 2: PostgreSQL connection URL (psycopg2 dialect). When unset the
    # backend falls back to an in-memory SQLite engine so unit tests and
    # local dev never break on a missing database.
    database_url: str = ""
    # Phase 2: Firebase Storage bucket name. When empty the storage service
    # refuses writes/reads so the backend fails loudly when storage is not configured.
    firebase_storage_bucket: str = ""

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    max_upload_mb: int = 15
    user_storage_limit_mb: int = 100
    upload_daily_limit: int = 10
    # Spec §8.10: signed download/view URLs must expire in 15 minutes or less.
    signed_url_ttl_seconds: int = 900
    ai_daily_limit: int = 30

    routing_provider: str = "osrm"
    osrm_base_url: str = "https://router.project-osrm.org"
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    routing_user_agent: str = "Gochano/1.0 (configure SUPPORT_EMAIL before public release)"
    commute_ml_min_total_reports: int = 500
    commute_ml_min_mode_reports: int = 150

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )



@lru_cache
def get_settings() -> Settings:
    return Settings()
