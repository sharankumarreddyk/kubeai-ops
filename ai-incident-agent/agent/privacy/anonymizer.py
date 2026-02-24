"""Data anonymizer for sanitizing sensitive information before sending to AI services."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .config import (
    AnonymizationAction,
    AnonymizationRule,
    PrivacyConfig,
    SensitiveDataType,
    DEFAULT_ANONYMIZATION_RULES,
    get_default_privacy_config,
)


@dataclass
class AnonymizationResult:
    """Result of an anonymization operation."""

    original_hash: str  # Hash of original value for correlation (never store original)
    anonymized_value: str
    data_type: SensitiveDataType
    action: AnonymizationAction
    position: tuple[int, int]  # (start, end) position in original text


@dataclass
class AnonymizationReport:
    """Report of all anonymizations performed on a piece of data."""

    timestamp: datetime = field(default_factory=datetime.utcnow)
    total_anonymizations: int = 0
    anonymizations_by_type: dict[str, int] = field(default_factory=dict)
    anonymizations_by_action: dict[str, int] = field(default_factory=dict)
    field_paths: list[str] = field(default_factory=list)

    def add_anonymization(
        self,
        data_type: SensitiveDataType,
        action: AnonymizationAction,
        field_path: str = "",
    ) -> None:
        """Record an anonymization in the report."""
        self.total_anonymizations += 1

        type_key = data_type.value
        self.anonymizations_by_type[type_key] = (
            self.anonymizations_by_type.get(type_key, 0) + 1
        )

        action_key = action.value
        self.anonymizations_by_action[action_key] = (
            self.anonymizations_by_action.get(action_key, 0) + 1
        )

        if field_path and field_path not in self.field_paths:
            self.field_paths.append(field_path)

    def to_dict(self) -> dict[str, Any]:
        """Convert report to dictionary for logging."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "total_anonymizations": self.total_anonymizations,
            "by_type": self.anonymizations_by_type,
            "by_action": self.anonymizations_by_action,
            "fields_affected": self.field_paths,
        }


class Anonymizer:
    """Anonymizer for sanitizing sensitive data before sending to AI services.

    Supports multiple anonymization strategies:
    - hash: SHA256 hash with salt (for IPs, identifiers)
    - redact: Replace with [REDACTED]
    - mask: Partial mask (email@domain.com -> e***@d***.com)
    - generalize: Remove specifics (prod-team-alpha -> prod-*)

    The anonymizer uses consistent hashing by default, so the same input
    always produces the same output, enabling correlation in AI analysis.
    """

    def __init__(
        self,
        config: PrivacyConfig | None = None,
        logger: Any = None,
    ) -> None:
        """Initialize the anonymizer.

        Args:
            config: Privacy configuration. Uses default if not provided.
            logger: Optional logger instance for logging anonymizations.
        """
        self.config = config or get_default_privacy_config()
        self._logger = logger or self._get_logger()
        self._compiled_patterns: dict[str, re.Pattern] = {}
        self._compile_patterns()

    def _get_logger(self) -> Any:
        """Get a logger instance."""
        try:
            from ..utils.logging import get_logger

            return get_logger(__name__)
        except ImportError:
            import logging

            return logging.getLogger(__name__)

    def _compile_patterns(self) -> None:
        """Compile regex patterns for better performance."""
        for rule in self.config.rules:
            if rule.enabled:
                try:
                    self._compiled_patterns[rule.pattern] = re.compile(rule.pattern)
                except re.error as e:
                    self._logger.warning(
                        "Invalid regex pattern in anonymization rule",
                        pattern=rule.pattern,
                        error=str(e),
                    )

    def _hash_value(self, value: str) -> str:
        """Hash a value using SHA256 with salt.

        Args:
            value: The value to hash

        Returns:
            First 16 characters of the hex digest for readability
        """
        salted = f"{self.config.hash_salt}:{value}"
        return hashlib.sha256(salted.encode()).hexdigest()[:16]

    def _redact_value(self, value: str) -> str:
        """Replace value with [REDACTED].

        Args:
            value: The value to redact

        Returns:
            The string "[REDACTED]"
        """
        return "[REDACTED]"

    def _mask_value(self, value: str) -> str:
        """Partially mask a value while preserving structure.

        For emails: user@domain.com -> u***@d***.com
        For other values: show first and last characters with *** in between

        Args:
            value: The value to mask

        Returns:
            Masked value
        """
        if "@" in value and self.config.preserve_format:
            # Email masking
            parts = value.split("@")
            if len(parts) == 2:
                local, domain = parts
                domain_parts = domain.rsplit(".", 1)
                if len(domain_parts) == 2:
                    domain_name, tld = domain_parts
                    masked_local = local[0] + "***" if local else "***"
                    masked_domain = domain_name[0] + "***" if domain_name else "***"
                    return f"{masked_local}@{masked_domain}.{tld}"

        # Generic masking: show first char, ***, last char
        if len(value) <= 2:
            return "***"
        return f"{value[0]}***{value[-1]}"

    def _generalize_value(self, value: str) -> str:
        """Generalize a value by removing specific identifiers.

        Examples:
            prod-team-alpha -> prod-*
            arn:aws:s3:::my-bucket -> arn:aws:s3:::*
            my-namespace-abc123 -> my-namespace-*

        Args:
            value: The value to generalize

        Returns:
            Generalized value with wildcards
        """
        # Handle ARNs specially
        if value.startswith("arn:aws:"):
            parts = value.split(":")
            if len(parts) >= 6:
                # Keep service and region, generalize the rest
                return ":".join(parts[:5]) + ":*"

        # Handle hyphenated identifiers
        parts = value.split("-")
        if len(parts) >= 2:
            # Keep first parts, generalize the last specific identifier
            # Look for UUID-like or hash-like suffixes
            if len(parts[-1]) >= 6 and any(c.isdigit() for c in parts[-1]):
                return "-".join(parts[:-1]) + "-*"

        # Handle slash-separated paths
        parts = value.split("/")
        if len(parts) >= 2:
            return "/".join(parts[:-1]) + "/*"

        # Default: keep first part of any separator
        for sep in ["-", "_", ".", "/"]:
            if sep in value:
                parts = value.split(sep)
                return parts[0] + sep + "*"

        return value[:4] + "*" if len(value) > 4 else value + "*"

    def _anonymize_match(
        self, match: re.Match, rule: AnonymizationRule
    ) -> tuple[str, AnonymizationResult]:
        """Anonymize a regex match according to the rule.

        Args:
            match: The regex match object
            rule: The anonymization rule to apply

        Returns:
            Tuple of (anonymized_value, AnonymizationResult)
        """
        original = match.group(0)

        # Handle groups - if the pattern has groups, anonymize the first group
        if match.groups():
            # Find the full match but anonymize just the sensitive part
            group_value = match.group(1) if match.group(1) else original
            prefix = original[: match.start(1) - match.start(0)]
            suffix = original[match.end(1) - match.start(0) :]

            if rule.action == AnonymizationAction.HASH:
                anonymized_part = self._hash_value(group_value)
            elif rule.action == AnonymizationAction.REDACT:
                anonymized_part = self._redact_value(group_value)
            elif rule.action == AnonymizationAction.MASK:
                anonymized_part = self._mask_value(group_value)
            else:  # GENERALIZE
                anonymized_part = self._generalize_value(group_value)

            anonymized = prefix + anonymized_part + suffix
        else:
            # No groups, anonymize the whole match
            if rule.action == AnonymizationAction.HASH:
                anonymized = self._hash_value(original)
            elif rule.action == AnonymizationAction.REDACT:
                anonymized = self._redact_value(original)
            elif rule.action == AnonymizationAction.MASK:
                anonymized = self._mask_value(original)
            else:  # GENERALIZE
                anonymized = self._generalize_value(original)

        result = AnonymizationResult(
            original_hash=self._hash_value(original),
            anonymized_value=anonymized,
            data_type=rule.type,
            action=rule.action,
            position=(match.start(), match.end()),
        )

        return anonymized, result

    def anonymize_text(
        self,
        text: str,
        report: AnonymizationReport | None = None,
        field_path: str = "",
    ) -> str:
        """Anonymize sensitive data in a text string.

        Args:
            text: The text to anonymize
            report: Optional report to track anonymizations
            field_path: Path to the field being anonymized (for reporting)

        Returns:
            Anonymized text
        """
        if not self.config.enabled:
            return text

        if not text or not isinstance(text, str):
            return text

        result = text

        # Apply each rule
        for rule in self.config.rules:
            if not rule.enabled:
                continue

            pattern = self._compiled_patterns.get(rule.pattern)
            if not pattern:
                continue

            # Find all matches and process from end to start to preserve positions
            matches = list(pattern.finditer(result))
            for match in reversed(matches):
                anonymized, anon_result = self._anonymize_match(match, rule)

                # Replace in the text
                result = result[: match.start()] + anonymized + result[match.end() :]

                # Record in report
                if report is not None:
                    report.add_anonymization(rule.type, rule.action, field_path)

        return result

    def anonymize_dict(
        self,
        data: dict[str, Any],
        report: AnonymizationReport | None = None,
        parent_path: str = "",
    ) -> dict[str, Any]:
        """Recursively anonymize sensitive data in a dictionary.

        Args:
            data: The dictionary to anonymize
            report: Optional report to track anonymizations
            parent_path: Path prefix for field tracking

        Returns:
            Anonymized dictionary
        """
        if not self.config.enabled:
            return data

        result: dict[str, Any] = {}

        for key, value in data.items():
            current_path = f"{parent_path}.{key}" if parent_path else key

            if isinstance(value, str):
                result[key] = self.anonymize_text(value, report, current_path)
            elif isinstance(value, dict):
                result[key] = self.anonymize_dict(value, report, current_path)
            elif isinstance(value, list):
                result[key] = self.anonymize_list(value, report, current_path)
            else:
                result[key] = value

        return result

    def anonymize_list(
        self,
        data: list[Any],
        report: AnonymizationReport | None = None,
        parent_path: str = "",
    ) -> list[Any]:
        """Recursively anonymize sensitive data in a list.

        Args:
            data: The list to anonymize
            report: Optional report to track anonymizations
            parent_path: Path prefix for field tracking

        Returns:
            Anonymized list
        """
        if not self.config.enabled:
            return data

        result: list[Any] = []

        for i, item in enumerate(data):
            current_path = f"{parent_path}[{i}]"

            if isinstance(item, str):
                result.append(self.anonymize_text(item, report, current_path))
            elif isinstance(item, dict):
                result.append(self.anonymize_dict(item, report, current_path))
            elif isinstance(item, list):
                result.append(self.anonymize_list(item, report, current_path))
            else:
                result.append(item)

        return result

    def anonymize(
        self,
        data: Any,
        log_report: bool | None = None,
    ) -> tuple[Any, AnonymizationReport]:
        """Anonymize any data structure.

        This is the main entry point for anonymization. It handles strings,
        dicts, lists, and nested combinations.

        Args:
            data: The data to anonymize (str, dict, list, or nested)
            log_report: Whether to log the anonymization report.
                        Defaults to config.log_anonymizations.

        Returns:
            Tuple of (anonymized_data, AnonymizationReport)
        """
        report = AnonymizationReport()

        if not self.config.enabled:
            return data, report

        if isinstance(data, str):
            result = self.anonymize_text(data, report)
        elif isinstance(data, dict):
            result = self.anonymize_dict(data, report)
        elif isinstance(data, list):
            result = self.anonymize_list(data, report)
        else:
            # Handle objects that can be converted to dict
            if hasattr(data, "__dict__"):
                result = self.anonymize_dict(data.__dict__, report)
            elif hasattr(data, "model_dump"):
                # Pydantic models
                result = self.anonymize_dict(data.model_dump(), report)
            else:
                result = data

        # Log the report if enabled
        should_log = (
            log_report if log_report is not None else self.config.log_anonymizations
        )
        if should_log and report.total_anonymizations > 0:
            self._logger.info(
                "Data anonymized before AI processing",
                **report.to_dict(),
            )

        return result, report

    def anonymize_for_ai(
        self,
        incident: dict[str, Any] | None = None,
        logs: list[dict[str, Any]] | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> tuple[
        dict[str, Any] | None,
        list[dict[str, Any]] | None,
        dict[str, Any] | None,
        AnonymizationReport,
    ]:
        """Anonymize incident data, logs, and metrics for AI analysis.

        This is a convenience method for the common use case of anonymizing
        all data before sending to an AI service.

        Args:
            incident: Incident data dictionary
            logs: List of log entries
            metrics: Metrics data dictionary

        Returns:
            Tuple of (anonymized_incident, anonymized_logs, anonymized_metrics, report)
        """
        report = AnonymizationReport()

        anonymized_incident = None
        if incident is not None:
            anonymized_incident = self.anonymize_dict(incident, report, "incident")

        anonymized_logs = None
        if logs is not None:
            anonymized_logs = self.anonymize_list(logs, report, "logs")

        anonymized_metrics = None
        if metrics is not None:
            anonymized_metrics = self.anonymize_dict(metrics, report, "metrics")

        # Log the report
        if self.config.log_anonymizations and report.total_anonymizations > 0:
            self._logger.info(
                "Data anonymized before AI processing",
                **report.to_dict(),
            )

        return anonymized_incident, anonymized_logs, anonymized_metrics, report

    def add_rule(self, rule: AnonymizationRule) -> None:
        """Add a new anonymization rule.

        Args:
            rule: The rule to add
        """
        self.config.rules.append(rule)
        if rule.enabled:
            try:
                self._compiled_patterns[rule.pattern] = re.compile(rule.pattern)
            except re.error as e:
                self._logger.warning(
                    "Invalid regex pattern in anonymization rule",
                    pattern=rule.pattern,
                    error=str(e),
                )

    def remove_rule(self, pattern: str) -> bool:
        """Remove an anonymization rule by pattern.

        Args:
            pattern: The regex pattern of the rule to remove

        Returns:
            True if a rule was removed, False otherwise
        """
        original_count = len(self.config.rules)
        self.config.rules = [r for r in self.config.rules if r.pattern != pattern]

        if pattern in self._compiled_patterns:
            del self._compiled_patterns[pattern]

        return len(self.config.rules) < original_count

    def disable_rule(self, data_type: SensitiveDataType) -> None:
        """Disable all rules for a specific data type.

        Args:
            data_type: The type of sensitive data to disable
        """
        for rule in self.config.rules:
            if rule.type == data_type:
                rule.enabled = False
                if rule.pattern in self._compiled_patterns:
                    del self._compiled_patterns[rule.pattern]

    def enable_rule(self, data_type: SensitiveDataType) -> None:
        """Enable all rules for a specific data type.

        Args:
            data_type: The type of sensitive data to enable
        """
        for rule in self.config.rules:
            if rule.type == data_type:
                rule.enabled = True
                try:
                    self._compiled_patterns[rule.pattern] = re.compile(rule.pattern)
                except re.error:
                    pass

    def get_stats(self) -> dict[str, Any]:
        """Get statistics about the anonymizer configuration.

        Returns:
            Dictionary with configuration statistics
        """
        enabled_rules = [r for r in self.config.rules if r.enabled]
        rules_by_type = {}
        rules_by_action = {}

        for rule in enabled_rules:
            type_key = rule.type.value
            rules_by_type[type_key] = rules_by_type.get(type_key, 0) + 1

            action_key = rule.action.value
            rules_by_action[action_key] = rules_by_action.get(action_key, 0) + 1

        return {
            "enabled": self.config.enabled,
            "total_rules": len(self.config.rules),
            "enabled_rules": len(enabled_rules),
            "rules_by_type": rules_by_type,
            "rules_by_action": rules_by_action,
            "consistent_hashing": self.config.consistent_hashing,
            "log_anonymizations": self.config.log_anonymizations,
        }
