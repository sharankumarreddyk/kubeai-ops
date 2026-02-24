"""Privacy module for data anonymization in the AI incident agent.

This module provides tools for sanitizing sensitive data before sending
to AI services like Claude or OpenAI. It supports multiple anonymization
strategies and comes with sensible defaults for common sensitive data types.

Example usage:
    from agent.privacy import Anonymizer, PrivacyConfig

    # Use default configuration
    anonymizer = Anonymizer()

    # Anonymize data
    anonymized_data, report = anonymizer.anonymize(sensitive_data)

    # Or use the convenience method for AI analysis
    incident, logs, metrics, report = anonymizer.anonymize_for_ai(
        incident=incident_data,
        logs=log_entries,
        metrics=metrics_data,
    )
"""

from .anonymizer import Anonymizer, AnonymizationReport, AnonymizationResult
from .config import (
    AnonymizationAction,
    AnonymizationRule,
    PrivacyConfig,
    SensitiveDataType,
    DEFAULT_ANONYMIZATION_RULES,
    get_default_privacy_config,
)

__all__ = [
    # Main classes
    "Anonymizer",
    "AnonymizationReport",
    "AnonymizationResult",
    # Configuration
    "PrivacyConfig",
    "AnonymizationRule",
    "AnonymizationAction",
    "SensitiveDataType",
    # Helpers
    "DEFAULT_ANONYMIZATION_RULES",
    "get_default_privacy_config",
]
