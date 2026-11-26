from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
DEV_SECRET = "insecure-dev-secret-change-me-please-0000"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    app_name: str = "Music Room API"
    app_version: str = "0.1.0"

    database_url: str = "postgresql+asyncpg://musicroom:musicroom@localhost:5433/musicroom"
    redis_url: str = "redis://localhost:6380/0"
    # Per worker process; keep workers * (pool + overflow) below Postgres max_connections (100).
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_pool_timeout: int = 10
    # Max wait for a row lock (hot playlist / event) before answering 503 "busy".
    db_lock_timeout_ms: int = 5000
    public_base_url: str = "http://localhost:8000"
    cors_origins: Annotated[list[str], NoDecode] = ["*"]

    jwt_secret: str = DEV_SECRET
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    email_token_ttl_hours: int = 24
    reset_token_ttl_minutes: int = 30

    max_failed_logins: int = 5
    # Per client IP and minute on login / register / social login. Raise it only for load tests.
    auth_rate_limit_per_minute: int = 10
    lockout_minutes: int = 15

    email_backend: Literal["smtp", "console", "memory"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = False
    mail_from: str = "Music Room <no-reply@musicroom.local>"

    google_client_ids: Annotated[list[str], NoDecode] = []
    facebook_app_id: str = ""
    facebook_app_secret: str = ""

    deezer_api_url: str = "https://api.deezer.com"

    # iBeacon proximity UUID shared by every Music Room beacon (bonus IoT).
    beacon_uuid: str = "4d555349-4352-4f4f-4d00-000000000042"

    # Free vs premium (bonus). Premium is unlimited.
    subscriptions_enforced: bool = True
    free_max_playlists: int = 3
    free_max_events: int = 3
    free_max_delegates_per_device: int = 1

    @field_validator("cors_origins", "google_client_ids", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return value

    @model_validator(mode="after")
    def _no_dev_defaults_in_prod(self) -> "Settings":
        if self.env == "prod" and self.jwt_secret == DEV_SECRET:
            raise ValueError("JWT_SECRET must be set in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
