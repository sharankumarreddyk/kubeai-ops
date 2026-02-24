"""Tests for the privacy/anonymizer module."""

import hashlib
import pytest
from typing import Any

from agent.privacy import (
    Anonymizer,
    AnonymizationReport,
    AnonymizationResult,
    PrivacyConfig,
    AnonymizationRule,
    AnonymizationAction,
    SensitiveDataType,
    DEFAULT_ANONYMIZATION_RULES,
    get_default_privacy_config,
)


class TestAnonymizationStrategies:
    """Test suite for different anonymization strategies."""

    @pytest.fixture
    def anonymizer(self) -> Anonymizer:
        """Create a default anonymizer instance."""
        return Anonymizer()

    def test_hash_strategy_produces_consistent_output(self, anonymizer: Anonymizer) -> None:
        """Test that hash strategy produces consistent output for same input."""
        text1 = "User IP is 192.168.1.100 and another is 192.168.1.100"
        result1, _ = anonymizer.anonymize(text1)

        # The same IP should produce the same hash
        assert result1.count(result1.split()[3]) == 2  # Both IPs should have same hash

        # Same input should produce same output (consistent hashing)
        result2, _ = anonymizer.anonymize(text1)
        assert result1 == result2

    def test_hash_strategy_different_inputs_different_outputs(self, anonymizer: Anonymizer) -> None:
        """Test that different inputs produce different hashes."""
        text1 = "IP: 192.168.1.100"
        text2 = "IP: 192.168.1.101"

        result1, _ = anonymizer.anonymize(text1)
        result2, _ = anonymizer.anonymize(text2)

        # Different IPs should produce different hashes
        assert result1 != result2

    def test_redact_strategy(self) -> None:
        """Test that redact strategy replaces with [REDACTED]."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"password:\s*\S+",
                    type=SensitiveDataType.PASSWORD,
                    action=AnonymizationAction.REDACT,
                )
            ],
        )
        anonymizer = Anonymizer(config=config)

        text = "Config: password: super_secret_123"
        result, report = anonymizer.anonymize(text)

        assert "[REDACTED]" in result
        assert "super_secret_123" not in result
        assert report.total_anonymizations == 1

    def test_mask_strategy_email(self) -> None:
        """Test that mask strategy partially masks emails."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b",
                    type=SensitiveDataType.EMAIL,
                    action=AnonymizationAction.MASK,
                )
            ],
        )
        anonymizer = Anonymizer(config=config)

        text = "Contact: john.doe@example.com"
        result, report = anonymizer.anonymize(text)

        # Should mask but preserve structure
        assert "john.doe@example.com" not in result
        assert "@" in result  # Email structure preserved
        assert ".com" in result  # TLD preserved
        assert result.startswith("Contact: j")  # First char preserved
        assert report.total_anonymizations == 1

    def test_mask_strategy_generic_value(self) -> None:
        """Test mask strategy on generic values."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"token:\s*(\S+)",
                    type=SensitiveDataType.API_KEY,
                    action=AnonymizationAction.MASK,
                )
            ],
        )
        anonymizer = Anonymizer(config=config)

        text = "token: abc123xyz"
        result, report = anonymizer.anonymize(text)

        # Generic mask: first char + *** + last char
        assert "abc123xyz" not in result
        assert "token:" in result

    def test_generalize_strategy_aws_arn(self) -> None:
        """Test that generalize strategy removes specifics from ARNs."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"arn:aws:[a-z0-9-]+:[a-z0-9-]*:[0-9]*:[a-zA-Z0-9-_/:.]+",
                    type=SensitiveDataType.AWS_ARN,
                    action=AnonymizationAction.GENERALIZE,
                )
            ],
        )
        anonymizer = Anonymizer(config=config)

        text = "Resource: arn:aws:s3:::my-secret-bucket/path/to/file"
        result, report = anonymizer.anonymize(text)

        # Should generalize but keep service info
        assert "my-secret-bucket" not in result
        assert "arn:aws:s3" in result
        assert report.total_anonymizations == 1

    def test_generalize_strategy_hyphenated_identifier(self) -> None:
        """Test generalize strategy on hyphenated identifiers."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"pod-[a-z0-9-]+",
                    type=SensitiveDataType.CUSTOM,
                    action=AnonymizationAction.GENERALIZE,
                )
            ],
        )
        anonymizer = Anonymizer(config=config)

        text = "Pod name: pod-api-gateway-abc123"
        result, report = anonymizer.anonymize(text)

        # Should generalize the specific identifier
        assert "abc123" not in result
        assert "pod-" in result


class TestSensitiveDataDetection:
    """Test suite for detecting sensitive data patterns."""

    @pytest.fixture
    def anonymizer(self) -> Anonymizer:
        """Create a default anonymizer with all default rules."""
        return Anonymizer(config=get_default_privacy_config())

    def test_detect_ipv4_address(self, anonymizer: Anonymizer) -> None:
        """Test detection of IPv4 addresses."""
        text = "Server at 192.168.1.100 is responding"
        result, report = anonymizer.anonymize(text)

        assert "192.168.1.100" not in result
        assert report.anonymizations_by_type.get("ip_address", 0) > 0

    def test_detect_multiple_ipv4_addresses(self, anonymizer: Anonymizer) -> None:
        """Test detection of multiple IPv4 addresses."""
        text = "Traffic from 10.0.0.1 to 10.0.0.2 and 192.168.1.1"
        result, report = anonymizer.anonymize(text)

        assert "10.0.0.1" not in result
        assert "10.0.0.2" not in result
        assert "192.168.1.1" not in result
        assert report.anonymizations_by_type.get("ip_address", 0) >= 3

    def test_detect_email_address(self, anonymizer: Anonymizer) -> None:
        """Test detection of email addresses."""
        text = "Contact admin@company.com for support"
        result, report = anonymizer.anonymize(text)

        assert "admin@company.com" not in result
        assert report.anonymizations_by_type.get("email", 0) > 0

    def test_detect_aws_account_id(self, anonymizer: Anonymizer) -> None:
        """Test detection of AWS account IDs (12 digits)."""
        text = "AWS account: 123456789012"
        result, report = anonymizer.anonymize(text)

        assert "123456789012" not in result
        assert report.anonymizations_by_type.get("aws_account_id", 0) > 0

    def test_detect_credit_card_visa(self, anonymizer: Anonymizer) -> None:
        """Test detection of Visa credit card numbers."""
        text = "Card: 4111111111111111"
        result, report = anonymizer.anonymize(text)

        assert "4111111111111111" not in result
        assert report.anonymizations_by_type.get("credit_card", 0) > 0

    def test_detect_credit_card_mastercard(self, anonymizer: Anonymizer) -> None:
        """Test detection of Mastercard credit card numbers."""
        text = "Card: 5500000000000004"
        result, report = anonymizer.anonymize(text)

        assert "5500000000000004" not in result

    def test_detect_api_key_patterns(self, anonymizer: Anonymizer) -> None:
        """Test detection of common API key patterns."""
        text = "Using sk-live-abc123def456ghi789jkl012mno345"
        result, report = anonymizer.anonymize(text)

        assert "sk-live-abc123def456ghi789jkl012mno345" not in result

    def test_detect_bearer_token(self, anonymizer: Anonymizer) -> None:
        """Test detection of Bearer tokens."""
        text = "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.abc123"
        result, report = anonymizer.anonymize(text)

        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in result
        assert report.anonymizations_by_type.get("bearer_token", 0) > 0

    def test_detect_password_in_config(self, anonymizer: Anonymizer) -> None:
        """Test detection of passwords in configuration."""
        text = "password=my_super_secret_password123"
        result, report = anonymizer.anonymize(text)

        assert "my_super_secret_password123" not in result
        assert report.anonymizations_by_type.get("password", 0) > 0

    def test_detect_secret_in_env_var(self, anonymizer: Anonymizer) -> None:
        """Test detection of secrets in environment variable format."""
        text = "API_KEY=sk_test_abc123def456ghi789"
        result, report = anonymizer.anonymize(text)

        assert "sk_test_abc123def456ghi789" not in result


class TestAnonymizationConsistency:
    """Test suite for anonymization consistency (correlation support)."""

    def test_same_value_produces_same_hash(self) -> None:
        """Test that the same value always produces the same anonymized output."""
        config = get_default_privacy_config()
        anonymizer1 = Anonymizer(config=config)
        anonymizer2 = Anonymizer(config=config)

        text = "IP: 192.168.1.100"

        result1, _ = anonymizer1.anonymize(text)
        result2, _ = anonymizer2.anonymize(text)

        # Same input with same config should produce same output
        assert result1 == result2

    def test_consistent_hashing_across_multiple_occurrences(self) -> None:
        """Test that same value in different places gets same hash."""
        anonymizer = Anonymizer()

        text = """
        Source: 192.168.1.100
        Destination: 192.168.1.200
        Related source: 192.168.1.100
        """

        result, _ = anonymizer.anonymize(text)

        # Extract the hashed values
        lines = result.strip().split("\n")
        source_hash = lines[0].split(": ")[1].strip()
        related_source_hash = lines[2].split(": ")[1].strip()

        # Same IP should have same hash
        assert source_hash == related_source_hash

    def test_different_salts_produce_different_hashes(self) -> None:
        """Test that different salts produce different anonymized values."""
        config1 = PrivacyConfig(
            enabled=True,
            hash_salt="salt1",
            rules=DEFAULT_ANONYMIZATION_RULES,
        )
        config2 = PrivacyConfig(
            enabled=True,
            hash_salt="salt2",
            rules=DEFAULT_ANONYMIZATION_RULES,
        )

        anonymizer1 = Anonymizer(config=config1)
        anonymizer2 = Anonymizer(config=config2)

        text = "IP: 192.168.1.100"

        result1, _ = anonymizer1.anonymize(text)
        result2, _ = anonymizer2.anonymize(text)

        # Different salts should produce different outputs
        assert result1 != result2


class TestAnonymizationReport:
    """Test suite for anonymization reporting."""

    def test_report_counts_anonymizations(self) -> None:
        """Test that report accurately counts anonymizations."""
        anonymizer = Anonymizer()

        text = "IP 192.168.1.1 and email user@test.com"
        _, report = anonymizer.anonymize(text)

        assert report.total_anonymizations >= 2

    def test_report_tracks_types(self) -> None:
        """Test that report tracks anonymization types."""
        anonymizer = Anonymizer()

        text = "IP: 192.168.1.1, Email: test@example.com"
        _, report = anonymizer.anonymize(text)

        assert "ip_address" in report.anonymizations_by_type
        assert "email" in report.anonymizations_by_type

    def test_report_tracks_actions(self) -> None:
        """Test that report tracks anonymization actions."""
        anonymizer = Anonymizer()

        text = "IP: 192.168.1.1, Password: secret123"
        _, report = anonymizer.anonymize(text)

        # IP uses hash, password uses redact
        assert len(report.anonymizations_by_action) >= 1

    def test_report_to_dict(self) -> None:
        """Test report serialization to dictionary."""
        anonymizer = Anonymizer()

        text = "IP: 192.168.1.1"
        _, report = anonymizer.anonymize(text)

        report_dict = report.to_dict()

        assert "timestamp" in report_dict
        assert "total_anonymizations" in report_dict
        assert "by_type" in report_dict
        assert "by_action" in report_dict


class TestDictAndListAnonymization:
    """Test suite for anonymizing complex data structures."""

    @pytest.fixture
    def anonymizer(self) -> Anonymizer:
        """Create a default anonymizer."""
        return Anonymizer()

    def test_anonymize_dict(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing a dictionary."""
        data = {
            "server_ip": "192.168.1.100",
            "admin_email": "admin@company.com",
            "message": "Normal text",
        }

        result, report = anonymizer.anonymize(data)

        assert isinstance(result, dict)
        assert "192.168.1.100" not in result["server_ip"]
        assert "admin@company.com" not in result["admin_email"]
        assert result["message"] == "Normal text"  # Unchanged

    def test_anonymize_nested_dict(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing nested dictionaries."""
        data = {
            "outer": {
                "inner": {
                    "ip": "10.0.0.1",
                }
            }
        }

        result, report = anonymizer.anonymize(data)

        assert "10.0.0.1" not in result["outer"]["inner"]["ip"]

    def test_anonymize_list(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing a list."""
        data = ["192.168.1.1", "192.168.1.2", "normal text"]

        result, report = anonymizer.anonymize(data)

        assert isinstance(result, list)
        assert len(result) == 3
        assert "192.168.1.1" not in result[0]
        assert "192.168.1.2" not in result[1]
        assert result[2] == "normal text"

    def test_anonymize_list_of_dicts(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing a list of dictionaries."""
        data = [
            {"ip": "192.168.1.1", "name": "server1"},
            {"ip": "192.168.1.2", "name": "server2"},
        ]

        result, report = anonymizer.anonymize(data)

        assert isinstance(result, list)
        assert "192.168.1.1" not in result[0]["ip"]
        assert "192.168.1.2" not in result[1]["ip"]

    def test_anonymize_for_ai_method(self, anonymizer: Anonymizer) -> None:
        """Test the anonymize_for_ai convenience method."""
        incident = {
            "id": "inc-123",
            "source_ip": "192.168.1.100",
        }
        logs = [
            {"message": "Connection from 10.0.0.1"},
            {"message": "Email sent to user@test.com"},
        ]
        metrics = {
            "server": "192.168.1.200",
            "value": 42,
        }

        anon_incident, anon_logs, anon_metrics, report = anonymizer.anonymize_for_ai(
            incident=incident,
            logs=logs,
            metrics=metrics,
        )

        assert "192.168.1.100" not in str(anon_incident)
        assert "10.0.0.1" not in str(anon_logs)
        assert "user@test.com" not in str(anon_logs)
        assert "192.168.1.200" not in str(anon_metrics)
        assert anon_metrics["value"] == 42  # Non-sensitive unchanged


class TestPrivacyConfiguration:
    """Test suite for privacy configuration."""

    def test_default_config_has_rules(self) -> None:
        """Test that default config includes rules."""
        config = get_default_privacy_config()

        assert config.enabled is True
        assert len(config.rules) > 0

    def test_disabled_anonymizer_passes_through(self) -> None:
        """Test that disabled anonymizer passes data through unchanged."""
        config = PrivacyConfig(enabled=False)
        anonymizer = Anonymizer(config=config)

        text = "IP: 192.168.1.100"
        result, report = anonymizer.anonymize(text)

        assert result == text
        assert report.total_anonymizations == 0

    def test_custom_rule(self) -> None:
        """Test adding a custom anonymization rule."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"CUSTOM-\d{4}",
                    type=SensitiveDataType.CUSTOM,
                    action=AnonymizationAction.REDACT,
                    description="Custom identifier",
                )
            ],
        )
        anonymizer = Anonymizer(config=config)

        text = "ID: CUSTOM-1234"
        result, report = anonymizer.anonymize(text)

        assert "CUSTOM-1234" not in result
        assert "[REDACTED]" in result

    def test_merge_with_defaults(self) -> None:
        """Test merging custom config with defaults."""
        custom_config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b",
                    type=SensitiveDataType.EMAIL,
                    action=AnonymizationAction.REDACT,  # Override default mask
                    description="Emails - redact instead of mask",
                )
            ],
        )

        merged = custom_config.merge_with_defaults(DEFAULT_ANONYMIZATION_RULES)

        # Should have both custom and default rules
        assert len(merged.rules) > 1

        # Custom email rule should take precedence
        email_rules = [r for r in merged.rules if r.type == SensitiveDataType.EMAIL]
        assert len(email_rules) == 1
        assert email_rules[0].action == AnonymizationAction.REDACT

    def test_add_rule_dynamically(self) -> None:
        """Test adding rules dynamically."""
        anonymizer = Anonymizer(config=PrivacyConfig(enabled=True, rules=[]))

        # Initially no rules
        text = "CUSTOM-ID-123"
        result1, _ = anonymizer.anonymize(text)
        assert result1 == text

        # Add rule
        anonymizer.add_rule(
            AnonymizationRule(
                pattern=r"CUSTOM-ID-\d+",
                type=SensitiveDataType.CUSTOM,
                action=AnonymizationAction.REDACT,
            )
        )

        result2, report = anonymizer.anonymize(text)
        assert "CUSTOM-ID-123" not in result2
        assert report.total_anonymizations == 1

    def test_remove_rule(self) -> None:
        """Test removing rules."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"TEST-\d+",
                    type=SensitiveDataType.CUSTOM,
                    action=AnonymizationAction.REDACT,
                )
            ],
        )
        anonymizer = Anonymizer(config=config)

        # Rule is active
        text = "ID: TEST-123"
        result1, _ = anonymizer.anonymize(text)
        assert "TEST-123" not in result1

        # Remove rule
        removed = anonymizer.remove_rule(r"TEST-\d+")
        assert removed is True

        # Rule is no longer active
        result2, _ = anonymizer.anonymize(text)
        assert "TEST-123" in result2

    def test_disable_enable_rule_by_type(self) -> None:
        """Test disabling and enabling rules by type."""
        anonymizer = Anonymizer()

        text = "IP: 192.168.1.100"

        # Initially active
        result1, report1 = anonymizer.anonymize(text)
        assert "192.168.1.100" not in result1

        # Disable IP rules
        anonymizer.disable_rule(SensitiveDataType.IP_ADDRESS)
        result2, report2 = anonymizer.anonymize(text)
        assert "192.168.1.100" in result2

        # Re-enable IP rules
        anonymizer.enable_rule(SensitiveDataType.IP_ADDRESS)
        result3, report3 = anonymizer.anonymize(text)
        assert "192.168.1.100" not in result3


class TestEdgeCases:
    """Test suite for edge cases and error handling."""

    def test_empty_string(self) -> None:
        """Test anonymizing empty string."""
        anonymizer = Anonymizer()
        result, report = anonymizer.anonymize("")

        assert result == ""
        assert report.total_anonymizations == 0

    def test_none_value(self) -> None:
        """Test anonymizing None value."""
        anonymizer = Anonymizer()
        result, report = anonymizer.anonymize(None)

        assert result is None
        assert report.total_anonymizations == 0

    def test_non_string_values_in_dict(self) -> None:
        """Test that non-string values in dicts are preserved."""
        anonymizer = Anonymizer()

        data = {
            "count": 42,
            "ratio": 3.14,
            "active": True,
            "items": None,
        }

        result, report = anonymizer.anonymize(data)

        assert result["count"] == 42
        assert result["ratio"] == 3.14
        assert result["active"] is True
        assert result["items"] is None

    def test_invalid_regex_pattern_handled(self) -> None:
        """Test that invalid regex patterns are handled gracefully."""
        config = PrivacyConfig(
            enabled=True,
            rules=[
                AnonymizationRule(
                    pattern=r"[invalid(regex",  # Invalid regex
                    type=SensitiveDataType.CUSTOM,
                    action=AnonymizationAction.REDACT,
                )
            ],
        )

        # Should not raise, just log warning
        anonymizer = Anonymizer(config=config)

        text = "Some text"
        result, report = anonymizer.anonymize(text)

        assert result == text

    def test_overlapping_patterns(self) -> None:
        """Test handling of overlapping sensitive data patterns."""
        anonymizer = Anonymizer()

        # IP and potentially other patterns might overlap
        text = "Contact 192.168.1.100 or 10.0.0.1"
        result, report = anonymizer.anonymize(text)

        assert "192.168.1.100" not in result
        assert "10.0.0.1" not in result

    def test_get_stats(self) -> None:
        """Test getting anonymizer statistics."""
        anonymizer = Anonymizer()
        stats = anonymizer.get_stats()

        assert "enabled" in stats
        assert "total_rules" in stats
        assert "enabled_rules" in stats
        assert "rules_by_type" in stats
        assert "rules_by_action" in stats
        assert stats["enabled"] is True
        assert stats["total_rules"] > 0


class TestRealWorldScenarios:
    """Test suite for real-world incident data scenarios."""

    @pytest.fixture
    def anonymizer(self) -> Anonymizer:
        """Create a default anonymizer."""
        return Anonymizer()

    def test_kubernetes_log_entry(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing a Kubernetes-style log entry."""
        log = {
            "timestamp": "2024-01-15T10:30:00Z",
            "level": "error",
            "message": "Connection refused from 10.244.1.15 to database at 192.168.1.50:5432",
            "pod": "api-gateway-7f8b9c6d4-abc12",
            "namespace": "production",
        }

        result, report = anonymizer.anonymize(log)

        assert "10.244.1.15" not in result["message"]
        assert "192.168.1.50" not in result["message"]
        assert result["namespace"] == "production"

    def test_alertmanager_webhook(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing an AlertManager webhook payload."""
        webhook = {
            "alerts": [
                {
                    "labels": {
                        "alertname": "HighCPU",
                        "instance": "192.168.1.100:9100",
                        "severity": "critical",
                    },
                    "annotations": {
                        "summary": "High CPU on 192.168.1.100",
                        "description": "CPU usage > 90% for node 192.168.1.100",
                    },
                }
            ],
            "commonLabels": {
                "team": "platform",
                "contact": "oncall@company.com",
            },
        }

        result, report = anonymizer.anonymize(webhook)

        # IPs should be anonymized
        assert "192.168.1.100" not in str(result)
        # Email should be anonymized
        assert "oncall@company.com" not in str(result)
        # Non-sensitive data preserved
        assert result["alerts"][0]["labels"]["alertname"] == "HighCPU"

    def test_prometheus_metric_data(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing Prometheus metric query results."""
        metrics = {
            "status": "success",
            "data": {
                "resultType": "vector",
                "result": [
                    {
                        "metric": {
                            "__name__": "container_cpu_usage",
                            "instance": "10.0.0.5:8080",
                            "pod": "order-service-abc123",
                        },
                        "value": [1705320000, "0.85"],
                    }
                ],
            },
        }

        result, report = anonymizer.anonymize(metrics)

        assert "10.0.0.5" not in str(result)
        assert result["status"] == "success"
        assert result["data"]["result"][0]["value"] == [1705320000, "0.85"]

    def test_incident_with_credentials(self, anonymizer: Anonymizer) -> None:
        """Test anonymizing incident data with embedded credentials."""
        incident = {
            "id": "inc-456",
            "title": "Database Connection Failed",
            "description": "Connection string: postgres://admin:password123@db.company.com:5432/prod",
            "metadata": {
                "api_key": "sk-prod-abc123xyz456",
                "aws_account": "123456789012",
            },
        }

        result, report = anonymizer.anonymize(incident)

        # Password should be anonymized
        assert "password123" not in result["description"]
        # API key should be anonymized
        assert "sk-prod-abc123xyz456" not in str(result["metadata"])
        # AWS account should be anonymized
        assert "123456789012" not in str(result["metadata"])
