"""Configuration settings for the API Gateway."""

from functools import lru_cache
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application settings
    app_name: str = "API Gateway"
    app_version: str = "1.0.0"
    debug: bool = False
    environment: str = Field(default="development", description="Runtime environment")

    # Server settings
    host: str = "0.0.0.0"
    port: int = 8000

    # Service URLs
    order_service_url: str = Field(
        default="http://order-service:8001",
        description="URL of the order service",
    )
    notification_service_url: str = Field(
        default="http://notification-service:8002",
        description="URL of the notification service",
    )

    # JWT settings
    jwt_secret_key: str = Field(
        default="your-secret-key-change-in-production",
        description="Secret key for JWT encoding/decoding",
    )
    jwt_algorithm: str = Field(default="HS256", description="JWT algorithm")
    jwt_token_expire_minutes: int = Field(
        default=30, description="Token expiration time in minutes"
    )

    # Rate limiting settings
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = Field(
        default=60, description="Maximum requests per minute per user"
    )
    rate_limit_requests_per_second: int = Field(
        default=10, description="Maximum requests per second per user"
    )
    rate_limit_global_requests_per_minute: int = Field(
        default=10000, description="Global rate limit per minute"
    )

    # Circuit breaker settings
    circuit_breaker_enabled: bool = True
    circuit_breaker_failure_threshold: int = Field(
        default=5, description="Number of failures before opening circuit"
    )
    circuit_breaker_recovery_timeout: int = Field(
        default=30, description="Seconds to wait before half-open state"
    )
    circuit_breaker_half_open_requests: int = Field(
        default=3, description="Number of requests allowed in half-open state"
    )

    # Redis settings (for rate limiting)
    redis_url: Optional[str] = Field(
        default=None, description="Redis URL for distributed rate limiting"
    )
    redis_password: Optional[str] = None

    # Telemetry settings
    telemetry_enabled: bool = True
    otlp_endpoint: str = Field(
        default="http://otel-collector:4317",
        description="OpenTelemetry collector endpoint",
    )
    service_name: str = "api-gateway"

    # CORS settings
    cors_origins: list[str] = Field(
        default=["*"], description="Allowed CORS origins"
    )
    cors_allow_credentials: bool = True
    cors_allow_methods: list[str] = Field(default=["*"])
    cors_allow_headers: list[str] = Field(default=["*"])

    # Logging
    log_level: str = Field(default="INFO", description="Logging level")
    log_format: str = Field(default="json", description="Log format: json or text")

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        """Validate environment value."""
        allowed = {"development", "staging", "production", "test"}
        if v.lower() not in allowed:
            raise ValueError(f"Environment must be one of: {allowed}")
        return v.lower()

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level."""
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if v.upper() not in allowed:
            raise ValueError(f"Log level must be one of: {allowed}")
        return v.upper()


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
