"""Configuration management for the AI incident agent using pydantic-settings."""

from enum import Enum
from functools import lru_cache
from typing import Any, TYPE_CHECKING

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from .ai_engine.base import AIEngine as AIEngineBase


class AIEngine(str, Enum):
    """AI engine selection for incident analysis."""

    CLAUDE = "claude"
    OPENAI = "openai"
    BEDROCK = "bedrock"
    OLLAMA = "ollama"
    LOCAL = "local"
    MOCK = "mock"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="INCIDENT_AGENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Server settings
    host: str = Field(default="0.0.0.0", description="Server host")
    port: int = Field(default=8080, description="Server port")
    debug: bool = Field(default=False, description="Enable debug mode")
    log_level: str = Field(default="INFO", description="Logging level")
    log_json: bool = Field(default=True, description="Use JSON log format")

    # AlertManager settings
    alertmanager_url: str = Field(
        default="http://alertmanager:9093",
        description="AlertManager URL",
    )
    alertmanager_external_url: str | None = Field(
        default=None,
        description="External URL for AlertManager links",
    )

    # Prometheus settings
    prometheus_url: str = Field(
        default="http://prometheus:9090",
        description="Prometheus URL",
    )
    prometheus_query_timeout: int = Field(
        default=30,
        description="Prometheus query timeout in seconds",
    )

    # Loki settings
    loki_url: str = Field(
        default="http://loki:3100",
        description="Loki URL for log queries",
    )
    loki_query_timeout: int = Field(
        default=60,
        description="Loki query timeout in seconds",
    )
    loki_max_entries: int = Field(
        default=5000,
        description="Maximum log entries to fetch",
    )

    # Kubernetes settings
    kubernetes_in_cluster: bool = Field(
        default=True,
        description="Whether running inside Kubernetes",
    )
    kubernetes_config_path: str | None = Field(
        default=None,
        description="Path to kubeconfig file (if not in cluster)",
    )
    kubernetes_namespace: str = Field(
        default="default",
        description="Default Kubernetes namespace",
    )

    # AI Engine settings
    ai_engine: AIEngine = Field(
        default=AIEngine.MOCK,
        description="AI engine to use for analysis",
    )
    anthropic_api_key: str | None = Field(
        default=None,
        description="Anthropic API key for Claude",
    )
    anthropic_model: str = Field(
        default="claude-sonnet-4-20250514",
        description="Claude model to use",
    )
    openai_api_key: str | None = Field(
        default=None,
        description="OpenAI API key for GPT models",
    )
    openai_model: str = Field(
        default="gpt-4o",
        description="OpenAI model to use (gpt-4o, gpt-4-turbo, gpt-3.5-turbo)",
    )
    ai_max_tokens: int = Field(
        default=4096,
        description="Maximum tokens for AI responses",
    )

    # AWS Bedrock settings
    bedrock_region: str = Field(
        default="us-east-1",
        description="AWS region for Bedrock",
    )
    bedrock_model_id: str = Field(
        default="anthropic.claude-3-sonnet-20240229-v1:0",
        description="Bedrock model ID to use",
    )
    bedrock_profile_name: str | None = Field(
        default=None,
        description="AWS profile name for Bedrock authentication",
    )
    bedrock_role_arn: str | None = Field(
        default=None,
        description="IAM role ARN to assume for Bedrock access",
    )
    aws_access_key_id: str | None = Field(
        default=None,
        description="AWS access key ID (prefer IAM roles over static credentials)",
    )
    aws_secret_access_key: str | None = Field(
        default=None,
        description="AWS secret access key (prefer IAM roles over static credentials)",
    )

    # Ollama settings (local LLM via Ollama)
    ollama_endpoint: str = Field(
        default="http://localhost:11434",
        description="Ollama server endpoint URL",
    )
    ollama_model: str = Field(
        default="llama3.2",
        description="Ollama model to use (e.g., llama3.2, mistral, codellama)",
    )
    ollama_context_window: int = Field(
        default=8192,
        description="Context window size for Ollama model",
    )
    ollama_timeout: float = Field(
        default=120.0,
        description="Timeout in seconds for Ollama requests",
    )
    ollama_auto_pull: bool = Field(
        default=True,
        description="Automatically pull model if not available",
    )

    # Local LLM settings (generic local inference)
    local_llm_backend: str = Field(
        default="ollama",
        description="Local LLM backend (ollama, llamacpp, vllm, tgi, localai)",
    )
    local_llm_endpoint: str | None = Field(
        default=None,
        description="Local LLM server endpoint (defaults to backend-specific default)",
    )
    local_llm_model: str = Field(
        default="llama3.2",
        description="Local LLM model name",
    )
    local_llm_context_size: int = Field(
        default=4096,
        description="Context size for local LLM generation",
    )

    # Slack integration (legacy webhook-based)
    slack_webhook_url: str | None = Field(
        default=None,
        description="Slack webhook URL for notifications",
    )
    slack_channel: str = Field(
        default="#incidents",
        description="Slack channel for notifications",
    )
    slack_enabled: bool = Field(
        default=False,
        description="Enable Slack notifications",
    )

    # ChatOps / Slack Bolt integration
    chatops_enabled: bool = Field(
        default=False,
        description="Enable ChatOps integration (Slack Bolt)",
    )
    slack_bot_token: str | None = Field(
        default=None,
        description="Slack Bot OAuth token (xoxb-...)",
    )
    slack_signing_secret: str | None = Field(
        default=None,
        description="Slack request signing secret",
    )
    slack_app_token: str | None = Field(
        default=None,
        description="Slack App-level token for Socket Mode (xapp-...)",
    )
    slack_default_channel: str = Field(
        default="#incidents",
        description="Default Slack channel for ChatOps notifications",
    )

    # Discord integration
    discord_bot_token: str | None = Field(
        default=None,
        description="Discord bot token for authentication",
    )
    discord_guild_id: str | None = Field(
        default=None,
        description="Discord server (guild) ID for guild-specific commands",
    )
    discord_notification_channel_id: str | None = Field(
        default=None,
        description="Discord channel ID for incident notifications",
    )
    discord_enabled: bool = Field(
        default=False,
        description="Enable Discord bot integration",
    )

    # Microsoft Teams integration
    teams_app_id: str | None = Field(
        default=None,
        description="Microsoft Teams Bot App ID (from Azure Bot registration)",
    )
    teams_app_password: str | None = Field(
        default=None,
        description="Microsoft Teams Bot App Password (from Azure Bot registration)",
    )
    teams_notification_channel_id: str | None = Field(
        default=None,
        description="Microsoft Teams channel ID for incident notifications",
    )
    teams_tenant_id: str | None = Field(
        default=None,
        description="Azure AD Tenant ID for Teams authentication",
    )
    teams_enabled: bool = Field(
        default=False,
        description="Enable Microsoft Teams bot integration",
    )

    # Database settings
    database_url: str = Field(
        default="sqlite+aiosqlite:///./incidents.db",
        description="Database connection URL",
    )
    database_pool_size: int = Field(
        default=5,
        description="Database connection pool size",
    )

    # Incident settings
    incident_cooldown_seconds: int = Field(
        default=300,
        description="Cooldown before creating new incident for same alerts",
    )
    incident_auto_resolve_seconds: int = Field(
        default=3600,
        description="Auto-resolve incidents after all alerts resolved for this duration",
    )
    incident_correlation_window_seconds: int = Field(
        default=300,
        description="Time window for correlating alerts into incidents",
    )

    # Log correlation settings
    log_correlation_window_minutes: int = Field(
        default=15,
        description="Time window around alert for log correlation",
    )
    log_correlation_before_minutes: int = Field(
        default=10,
        description="Minutes before alert to fetch logs",
    )
    log_correlation_after_minutes: int = Field(
        default=5,
        description="Minutes after alert to fetch logs",
    )

    # Alert deduplication
    alert_dedup_window_seconds: int = Field(
        default=60,
        description="Window for deduplicating identical alerts",
    )

    # Rate limiting
    webhook_rate_limit: int = Field(
        default=100,
        description="Maximum webhook requests per minute",
    )

    # Health check
    health_check_interval_seconds: int = Field(
        default=30,
        description="Interval for health checks",
    )

    # Anonymization settings
    anonymization_enabled: bool = Field(
        default=True,
        description="Enable data anonymization before sending to AI services",
    )
    anonymization_log_report: bool = Field(
        default=True,
        description="Log anonymization reports (without original values)",
    )
    anonymization_consistent_hashing: bool = Field(
        default=True,
        description="Use consistent hashing for correlation across anonymized data",
    )
    anonymization_hash_salt: str = Field(
        default="ai-incident-agent-v1",
        description="Salt for hashing sensitive data",
    )
    anonymization_rules: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Custom anonymization rules (pattern, type, action)",
    )

    # Runbook settings
    runbook_storage_path: str = Field(
        default="./runbooks",
        description="Path to store runbook YAML files",
    )
    runbook_auto_generate: bool = Field(
        default=True,
        description="Automatically generate runbooks from resolved incidents",
    )
    runbook_min_confidence: float = Field(
        default=0.3,
        description="Minimum confidence score for runbook matching (0.0-1.0)",
    )
    runbook_auto_execute: bool = Field(
        default=False,
        description="Automatically execute matched runbooks (requires approval for risky actions)",
    )
    runbook_max_auto_remediation_per_hour: int = Field(
        default=5,
        description="Maximum automatic remediation actions per hour per service",
    )
    runbook_require_approval_threshold: float = Field(
        default=0.9,
        description="Confidence threshold below which approval is required for auto-execution",
    )

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level is valid."""
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        v_upper = v.upper()
        if v_upper not in valid_levels:
            raise ValueError(f"Invalid log level: {v}. Must be one of {valid_levels}")
        return v_upper

    @field_validator("port")
    @classmethod
    def validate_port(cls, v: int) -> int:
        """Validate port is in valid range."""
        if not 1 <= v <= 65535:
            raise ValueError("Port must be between 1 and 65535")
        return v

    @field_validator("runbook_min_confidence", "runbook_require_approval_threshold")
    @classmethod
    def validate_confidence(cls, v: float) -> float:
        """Validate confidence values are in valid range."""
        if not 0.0 <= v <= 1.0:
            raise ValueError("Confidence values must be between 0.0 and 1.0")
        return v

    def get_loki_headers(self) -> dict[str, str]:
        """Get headers for Loki API requests."""
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def get_prometheus_headers(self) -> dict[str, str]:
        """Get headers for Prometheus API requests."""
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def is_claude_enabled(self) -> bool:
        """Check if Claude AI is enabled and configured."""
        return (
            self.ai_engine == AIEngine.CLAUDE
            and self.anthropic_api_key is not None
        )

    def is_openai_enabled(self) -> bool:
        """Check if OpenAI is enabled and configured."""
        return (
            self.ai_engine == AIEngine.OPENAI
            and self.openai_api_key is not None
        )

    def is_bedrock_enabled(self) -> bool:
        """Check if AWS Bedrock is enabled and configured.

        Bedrock can be authenticated via:
        - IAM roles (automatic in EKS with IRSA)
        - AWS profile
        - Assumed role
        - Static credentials
        """
        return self.ai_engine == AIEngine.BEDROCK

    def to_safe_dict(self) -> dict[str, Any]:
        """Get settings as dict with sensitive values masked."""
        data = self.model_dump()
        sensitive_keys = {
            "anthropic_api_key",
            "openai_api_key",
            "slack_webhook_url",
            "slack_bot_token",
            "slack_signing_secret",
            "slack_app_token",
            "discord_bot_token",
            "teams_app_password",
            "database_url",
            "anonymization_hash_salt",
            "aws_access_key_id",
            "aws_secret_access_key",
            "bedrock_role_arn",
        }
        for key in sensitive_keys:
            if data.get(key):
                data[key] = "***REDACTED***"
        return data

    def is_discord_enabled(self) -> bool:
        """Check if Discord bot is enabled and configured."""
        return self.discord_enabled and self.discord_bot_token is not None

    def is_teams_enabled(self) -> bool:
        """Check if Microsoft Teams bot is enabled and configured."""
        return (
            self.teams_enabled
            and self.teams_app_id is not None
            and self.teams_app_password is not None
        )

    def is_runbook_enabled(self) -> bool:
        """Check if runbook system is enabled.

        Returns:
            True if runbook auto-generation or auto-execution is enabled
        """
        return self.runbook_auto_generate or self.runbook_auto_execute

    def get_runbook_storage_path(self) -> "Path":
        """Get the resolved runbook storage path.

        Returns:
            Path object for runbook storage directory
        """
        from pathlib import Path
        path = Path(self.runbook_storage_path)
        if not path.is_absolute():
            # Relative to current working directory
            path = Path.cwd() / path
        return path

    def get_privacy_config(self) -> Any:
        """Get the privacy configuration based on settings.

        Returns:
            PrivacyConfig instance configured from settings
        """
        from .privacy import PrivacyConfig, AnonymizationRule, AnonymizationAction, SensitiveDataType

        # Parse custom rules from settings
        custom_rules = []
        for rule_dict in self.anonymization_rules:
            try:
                custom_rules.append(
                    AnonymizationRule(
                        pattern=rule_dict.get("pattern", ""),
                        type=SensitiveDataType(rule_dict.get("type", "custom")),
                        action=AnonymizationAction(rule_dict.get("action", "redact")),
                        description=rule_dict.get("description", ""),
                        enabled=rule_dict.get("enabled", True),
                    )
                )
            except (ValueError, KeyError):
                # Skip invalid rules
                pass

        config = PrivacyConfig(
            enabled=self.anonymization_enabled,
            log_anonymizations=self.anonymization_log_report,
            consistent_hashing=self.anonymization_consistent_hashing,
            hash_salt=self.anonymization_hash_salt,
            rules=custom_rules,
        )

        # Merge with defaults if no custom rules override them
        from .privacy import DEFAULT_ANONYMIZATION_RULES
        return config.merge_with_defaults(DEFAULT_ANONYMIZATION_RULES)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance.

    Returns:
        Settings instance loaded from environment
    """
    return Settings()


def refresh_settings() -> Settings:
    """Refresh settings from environment.

    Returns:
        New Settings instance
    """
    get_settings.cache_clear()
    return get_settings()


def create_ai_engine(settings: Settings | None = None) -> Any:
    """Factory function to create the appropriate AI engine based on settings.

    Args:
        settings: Application settings. If None, uses get_settings().

    Returns:
        An instance of the configured AI engine (ClaudeAIEngine, OpenAIEngine,
        BedrockEngine, or MockAIEngine)

    Raises:
        ValueError: If the configured engine requires an API key that is not set
    """
    from .ai_engine import ClaudeAIEngine, OpenAIEngine, MockAIEngine, BedrockEngine
    from .ai_engine.claude_engine import ClaudeConfig
    from .ai_engine.openai_engine import OpenAIConfig
    from .ai_engine.bedrock_engine import BedrockConfig

    if settings is None:
        settings = get_settings()

    if settings.ai_engine == AIEngine.CLAUDE:
        if not settings.anthropic_api_key:
            raise ValueError(
                "INCIDENT_AGENT_ANTHROPIC_API_KEY environment variable is required "
                "when using Claude AI engine"
            )
        config = ClaudeConfig(
            api_key=settings.anthropic_api_key,
            model=settings.anthropic_model,
            max_tokens=settings.ai_max_tokens,
        )
        return ClaudeAIEngine(config=config)

    elif settings.ai_engine == AIEngine.OPENAI:
        if not settings.openai_api_key:
            raise ValueError(
                "INCIDENT_AGENT_OPENAI_API_KEY environment variable is required "
                "when using OpenAI engine"
            )
        config = OpenAIConfig(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            max_tokens=settings.ai_max_tokens,
        )
        return OpenAIEngine(config=config)

    elif settings.ai_engine == AIEngine.BEDROCK:
        config = BedrockConfig(
            region=settings.bedrock_region,
            model_id=settings.bedrock_model_id,
            max_tokens=settings.ai_max_tokens,
            profile_name=settings.bedrock_profile_name,
            role_arn=settings.bedrock_role_arn,
            access_key_id=settings.aws_access_key_id,
            secret_access_key=settings.aws_secret_access_key,
        )
        return BedrockEngine(config=config)

    elif settings.ai_engine == AIEngine.OLLAMA:
        from .ai_engine.ollama_engine import OllamaConfig, OllamaEngine
        config = OllamaConfig(
            endpoint=settings.ollama_endpoint,
            model=settings.ollama_model,
            context_window=settings.ollama_context_window,
            timeout=settings.ollama_timeout,
            auto_pull=settings.ollama_auto_pull,
        )
        return OllamaEngine(config=config)

    elif settings.ai_engine == AIEngine.LOCAL:
        from .ai_engine.local_engine import LocalLLMConfig, LocalLLMEngine, LocalLLMBackend
        try:
            backend = LocalLLMBackend(settings.local_llm_backend)
        except ValueError:
            backend = LocalLLMBackend.OLLAMA
        config = LocalLLMConfig(
            backend=backend,
            endpoint=settings.local_llm_endpoint,
            model=settings.local_llm_model,
            context_size=settings.local_llm_context_size,
        )
        return LocalLLMEngine(config=config)

    else:
        # Default to mock engine
        return MockAIEngine()


