"""Privacy configuration model for data anonymization."""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AnonymizationAction(str, Enum):
    """Available anonymization strategies."""

    HASH = "hash"  # SHA256 hash (for IPs, identifiers)
    REDACT = "redact"  # Replace with [REDACTED]
    MASK = "mask"  # Partial mask (email@domain.com -> e***@d***.com)
    GENERALIZE = "generalize"  # Remove specifics (prod-team-alpha -> prod-*)


class SensitiveDataType(str, Enum):
    """Types of sensitive data that can be detected."""

    IP_ADDRESS = "ip_address"
    IPV6_ADDRESS = "ipv6_address"
    EMAIL = "email"
    AWS_ARN = "aws_arn"
    AWS_ACCOUNT_ID = "aws_account_id"
    KUBERNETES_SECRET = "kubernetes_secret"
    KUBERNETES_TOKEN = "kubernetes_token"
    CREDIT_CARD = "credit_card"
    API_KEY = "api_key"
    PASSWORD = "password"
    BEARER_TOKEN = "bearer_token"
    CUSTOM = "custom"


class AnonymizationRule(BaseModel):
    """Configuration for a single anonymization rule."""

    pattern: str = Field(..., description="Regex pattern to match sensitive data")
    type: SensitiveDataType = Field(
        ..., description="Type of sensitive data this rule detects"
    )
    action: AnonymizationAction = Field(
        ..., description="Anonymization strategy to apply"
    )
    description: str = Field(
        default="", description="Human-readable description of the rule"
    )
    enabled: bool = Field(default=True, description="Whether the rule is active")


class PrivacyConfig(BaseModel):
    """Privacy configuration for the AI incident agent."""

    enabled: bool = Field(
        default=True, description="Enable/disable anonymization globally"
    )
    log_anonymizations: bool = Field(
        default=True, description="Log what was anonymized (without original values)"
    )
    consistent_hashing: bool = Field(
        default=True,
        description="Use consistent hashing so same input produces same output for correlation",
    )
    hash_salt: str = Field(
        default="ai-incident-agent-v1",
        description="Salt for hashing to prevent rainbow table attacks",
    )
    rules: list[AnonymizationRule] = Field(
        default_factory=list, description="Custom anonymization rules"
    )
    preserve_format: bool = Field(
        default=True,
        description="Try to preserve format when masking (e.g., keep @ in emails)",
    )

    def merge_with_defaults(
        self, default_rules: list[AnonymizationRule]
    ) -> "PrivacyConfig":
        """Merge custom rules with default rules.

        Custom rules take precedence over defaults with the same type.
        """
        # Create a map of custom rules by type
        custom_types = {rule.type for rule in self.rules}

        # Add default rules that don't conflict with custom ones
        merged_rules = list(self.rules)
        for default_rule in default_rules:
            if default_rule.type not in custom_types:
                merged_rules.append(default_rule)

        return PrivacyConfig(
            enabled=self.enabled,
            log_anonymizations=self.log_anonymizations,
            consistent_hashing=self.consistent_hashing,
            hash_salt=self.hash_salt,
            rules=merged_rules,
            preserve_format=self.preserve_format,
        )


# Default anonymization rules for common sensitive data patterns
DEFAULT_ANONYMIZATION_RULES: list[AnonymizationRule] = [
    # IPv4 addresses
    AnonymizationRule(
        pattern=r"\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b",
        type=SensitiveDataType.IP_ADDRESS,
        action=AnonymizationAction.HASH,
        description="IPv4 addresses",
    ),
    # IPv6 addresses (simplified pattern)
    AnonymizationRule(
        pattern=r"\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b|\b(?:[0-9a-fA-F]{1,4}:){1,7}:(?:[0-9a-fA-F]{1,4})?(?::[0-9a-fA-F]{1,4}){0,6}\b|\b::(?:[0-9a-fA-F]{1,4}:){0,5}[0-9a-fA-F]{1,4}\b|\b[0-9a-fA-F]{1,4}::(?:[0-9a-fA-F]{1,4}:){0,5}[0-9a-fA-F]{1,4}\b",
        type=SensitiveDataType.IPV6_ADDRESS,
        action=AnonymizationAction.HASH,
        description="IPv6 addresses",
    ),
    # Email addresses
    AnonymizationRule(
        pattern=r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b",
        type=SensitiveDataType.EMAIL,
        action=AnonymizationAction.MASK,
        description="Email addresses",
    ),
    # AWS ARNs
    AnonymizationRule(
        pattern=r"\barn:aws:[a-z0-9-]+:[a-z0-9-]*:[0-9]*:[a-zA-Z0-9-_/:.]+\b",
        type=SensitiveDataType.AWS_ARN,
        action=AnonymizationAction.GENERALIZE,
        description="AWS ARNs",
    ),
    # AWS Account IDs (12 digits)
    AnonymizationRule(
        pattern=r"\b[0-9]{12}\b",
        type=SensitiveDataType.AWS_ACCOUNT_ID,
        action=AnonymizationAction.HASH,
        description="AWS Account IDs",
    ),
    # Kubernetes secrets in env vars or config
    AnonymizationRule(
        pattern=r"(?i)(?:secret|token|password|api_key|apikey|auth)[\s]*[:=][\s]*['\"]?([a-zA-Z0-9+/=_-]{16,})['\"]?",
        type=SensitiveDataType.KUBERNETES_SECRET,
        action=AnonymizationAction.REDACT,
        description="Kubernetes secrets and tokens in configuration",
    ),
    # Bearer tokens
    AnonymizationRule(
        pattern=r"(?i)bearer\s+([a-zA-Z0-9._-]+)",
        type=SensitiveDataType.BEARER_TOKEN,
        action=AnonymizationAction.REDACT,
        description="Bearer authentication tokens",
    ),
    # Credit card numbers (basic pattern for common formats)
    AnonymizationRule(
        pattern=r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13}|6(?:011|5[0-9]{2})[0-9]{12})\b",
        type=SensitiveDataType.CREDIT_CARD,
        action=AnonymizationAction.REDACT,
        description="Credit card numbers (Visa, MC, Amex, Discover)",
    ),
    # API keys (common patterns)
    AnonymizationRule(
        pattern=r"\b(?:sk|pk|api|key|token)[-_]?(?:live|test|prod|dev)?[-_]?[a-zA-Z0-9]{8,}\b",
        type=SensitiveDataType.API_KEY,
        action=AnonymizationAction.REDACT,
        description="API keys with common prefixes",
    ),
    # Generic API key patterns (key=value format)
    AnonymizationRule(
        pattern=r"(?i)(?:api[_-]?key|access[_-]?key|secret[_-]?key)[\s]*[:=][\s]*['\"]?([a-zA-Z0-9+/=_-]{8,})['\"]?",
        type=SensitiveDataType.API_KEY,
        action=AnonymizationAction.REDACT,
        description="API keys in key=value format",
    ),
    # Password patterns
    AnonymizationRule(
        pattern=r"(?i)(?:password|passwd|pwd)[\s]*[:=][\s]*['\"]?([^\s'\"]+)['\"]?",
        type=SensitiveDataType.PASSWORD,
        action=AnonymizationAction.REDACT,
        description="Passwords in configuration",
    ),
]


def get_default_privacy_config() -> PrivacyConfig:
    """Get the default privacy configuration with all default rules.

    Returns:
        PrivacyConfig with default anonymization rules enabled
    """
    return PrivacyConfig(
        enabled=True,
        log_anonymizations=True,
        consistent_hashing=True,
        rules=DEFAULT_ANONYMIZATION_RULES,
    )
