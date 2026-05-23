"""Configuration settings for the application."""

import os
from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql://scraping_user:scraping_pass@localhost:5432/scraping_db"
    )

    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    api_key: str = os.getenv("API_KEY", "dev-api-key-12345")

    http_timeout: int = int(os.getenv("HTTP_TIMEOUT", "10"))

    smtp_timeout: int = int(os.getenv("SMTP_TIMEOUT", "5"))

    max_retries: int = int(os.getenv("MAX_RETRIES", "3"))

    rate_limit_per_minute: int = 10

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()