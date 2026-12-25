"""Runtime settings, loaded from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./dev.db"
    public_base_url: str = "http://localhost:8000"

    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    validate_twilio_signature: bool = True
    twilio_voice: str = "Polly.Olivia-Neural"

    qualifier_model: str = "claude-haiku-5-5"
    # Headroom for adaptive thinking; the forced tool call itself needs ~100 tokens.
    qualifier_max_tokens: int = 300
    qualifier_effort: str = "low"

    run_background_worker: bool = True
    worker_interval_seconds: int = 60

    timezone: str = "Australia/Sydney"

    admin_alert_email: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
