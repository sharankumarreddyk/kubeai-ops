"""Configuration settings for the Notification Service."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application
    app_name: str = "Notification Service"
    app_version: str = "1.0.0"
    debug: bool = False
    environment: str = "development"

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/notifications",
        description="PostgreSQL connection URL",
    )

    # Redis (for caching and rate limiting)
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL",
    )

    # Email Provider Configuration
    email_provider: Literal["mock", "smtp", "ses"] = "mock"

    # SMTP Settings
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    smtp_from_email: str = "noreply@example.com"
    smtp_from_name: str = "Notification Service"

    # AWS SES Settings
    aws_region: str = "us-east-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    ses_from_email: str = "noreply@example.com"

    # SMS Provider Configuration
    sms_provider: Literal["mock", "twilio", "sns"] = "mock"

    # Twilio Settings
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    # Webhook Settings
    webhook_timeout: int = 30
    webhook_secret_key: str = "webhook-secret-key"

    # Retry Configuration
    max_retry_attempts: int = 3
    retry_base_delay: int = 60  # seconds
    retry_max_delay: int = 3600  # seconds

    # OpenTelemetry
    otel_enabled: bool = False
    otel_service_name: str = "notification-service"
    otel_exporter_otlp_endpoint: str = "http://localhost:4317"

    # Logging
    log_level: str = "INFO"
    log_format: str = "json"

    # Template Directory
    template_dir: str = "templates"

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
    }


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
