from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = (
        "postgresql+asyncpg://notifications:notifications@localhost:5432/notifications"
    )
    database_url_sync: str = (
        "postgresql+psycopg://notifications:notifications@localhost:5432/notifications"
    )
    redis_url: str = "redis://localhost:6379/0"
    api_key: str = "change-me"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@example.com"
    smtp_use_tls: bool = False
    telegram_bot_token: str = ""
    max_retries: int = 5
    retry_base_seconds: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()

