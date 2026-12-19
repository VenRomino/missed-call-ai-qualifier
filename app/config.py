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

    claude_model: str = "claude-haiku-4-5-20251001"
    claude_max_tokens: int = 120
    claude_temperature: float | None = 0.2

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
