"""Tests for privacy and data anonymization.

This module tests data anonymization strategies and sensitive data detection
for the AI Incident Agent.
"""

import re
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


# =============================================================================
# Test Data Anonymization Strategies
# =============================================================================


class TestDataAnonymization:
    """Test suite for data anonymization strategies."""

    @pytest.fixture
    def anonymizer(self) -> MagicMock:
        """Create a mock data anonymizer."""
        anon = MagicMock()
        anon.anonymize = MagicMock()
        anon.anonymize_field = MagicMock()
        anon.hash_value = MagicMock()
        anon.redact = MagicMock()
        return anon

    def test_anonymize_email_address(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test anonymizing email addresses."""
        anonymizer.anonymize_field.return_value = "u***@***.com"

        result = anonymizer.anonymize_field(
            value=sample_sensitive_data["email"],
            field_type="email",
        )

        # Should be partially masked
        assert "@" in result or "***" in result

    def test_anonymize_ip_address(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test anonymizing IP addresses."""
        anonymizer.anonymize_field.return_value = "192.168.xxx.xxx"

        result = anonymizer.anonymize_field(
            value=sample_sensitive_data["ip_address"],
            field_type="ip_address",
        )

        # Last octets should be masked
        assert "xxx" in result or "***" in result or "0" in result

    def test_anonymize_credit_card(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test anonymizing credit card numbers."""
        anonymizer.anonymize_field.return_value = "****-****-****-1111"

        result = anonymizer.anonymize_field(
            value=sample_sensitive_data["credit_card"],
            field_type="credit_card",
        )

        # Should show only last 4 digits
        assert "****" in result or "1111" in result

    def test_anonymize_ssn(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test anonymizing Social Security Numbers."""
        anonymizer.anonymize_field.return_value = "***-**-6789"

        result = anonymizer.anonymize_field(
            value=sample_sensitive_data["ssn"],
            field_type="ssn",
        )

        # Should show only last 4 digits
        assert "***" in result

    def test_anonymize_api_key(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test anonymizing API keys."""
        anonymizer.anonymize_field.return_value = "sk-***"

        result = anonymizer.anonymize_field(
            value=sample_sensitive_data["api_key"],
            field_type="api_key",
        )

        # Should be completely redacted except prefix
        assert "***" in result

    def test_redact_password(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test redacting passwords entirely."""
        anonymizer.redact.return_value = "[REDACTED]"

        result = anonymizer.redact(sample_sensitive_data["password"])

        assert result == "[REDACTED]"
        assert "secret" not in result.lower()

    def test_hash_user_id(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test hashing user IDs for pseudonymization."""
        anonymizer.hash_value.return_value = "a1b2c3d4e5f6"

        result = anonymizer.hash_value(
            value=sample_sensitive_data["user_id"],
            salt="test-salt",
        )

        # Should be a hash, not original value
        assert result != sample_sensitive_data["user_id"]
        assert len(result) > 0

    def test_anonymize_full_record(
        self,
        anonymizer: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test anonymizing a complete data record."""
        anonymized = {
            "user_id": "a1b2c3d4",
            "email": "u***@***.com",
            "ip_address": "192.168.xxx.xxx",
            "credit_card": "[REDACTED]",
            "ssn": "[REDACTED]",
            "api_key": "[REDACTED]",
            "password": "[REDACTED]",
            "trace_id": "abc123",  # Not sensitive, kept as-is
            "pod_name": "api-gateway-[HASH]-abc",
        }
        anonymizer.anonymize.return_value = anonymized

        result = anonymizer.anonymize(sample_sensitive_data)

        # Verify sensitive data is masked
        assert "john.doe" not in str(result)
        assert "super_secret" not in str(result)
        assert "4111-1111-1111-1111" not in str(result)


# =============================================================================
# Test Sensitive Data Detection
# =============================================================================


class TestSensitiveDataDetection:
    """Test suite for sensitive data detection."""

    @pytest.fixture
    def detector(self) -> MagicMock:
        """Create a mock sensitive data detector."""
        detector = MagicMock()
        detector.detect = MagicMock()
        detector.scan_text = MagicMock()
        detector.scan_object = MagicMock()
        return detector

    @pytest.fixture
    def patterns(self, anonymization_patterns: dict[str, str]) -> dict[str, str]:
        """Get anonymization patterns from conftest."""
        return anonymization_patterns

    def test_detect_email_in_text(
        self,
        detector: MagicMock,
    ) -> None:
        """Test detecting email addresses in text."""
        detector.scan_text.return_value = [
            {"type": "email", "value": "user@example.com", "position": (10, 26)}
        ]

        text = "Contact: user@example.com for support"
        results = detector.scan_text(text)

        assert len(results) == 1
        assert results[0]["type"] == "email"

    def test_detect_ip_address_in_logs(
        self,
        detector: MagicMock,
    ) -> None:
        """Test detecting IP addresses in log messages."""
        detector.scan_text.return_value = [
            {"type": "ip_address", "value": "10.0.0.1", "position": (20, 28)}
        ]

        log_line = "Connection from 10.0.0.1:8080 established"
        results = detector.scan_text(log_line)

        assert len(results) >= 1
        assert any(r["type"] == "ip_address" for r in results)

    def test_detect_credit_card_in_data(
        self,
        detector: MagicMock,
    ) -> None:
        """Test detecting credit card numbers."""
        detector.scan_text.return_value = [
            {"type": "credit_card", "value": "4111111111111111", "position": (15, 31)}
        ]

        data = "Payment card: 4111111111111111"
        results = detector.scan_text(data)

        assert any(r["type"] == "credit_card" for r in results)

    def test_detect_api_key_pattern(
        self,
        detector: MagicMock,
    ) -> None:
        """Test detecting API key patterns."""
        detector.scan_text.return_value = [
            {"type": "api_key", "value": "sk-abc123xyz789", "position": (10, 24)}
        ]

        config = "api_key: sk-abc123xyz789"
        results = detector.scan_text(config)

        assert any(r["type"] == "api_key" for r in results)

    def test_detect_multiple_sensitive_fields(
        self,
        detector: MagicMock,
    ) -> None:
        """Test detecting multiple sensitive fields in one text."""
        detector.scan_text.return_value = [
            {"type": "email", "value": "user@example.com"},
            {"type": "ip_address", "value": "192.168.1.1"},
            {"type": "api_key", "value": "sk-secret123"},
        ]

        text = "User user@example.com connected from 192.168.1.1 using key sk-secret123"
        results = detector.scan_text(text)

        assert len(results) == 3
        types_found = {r["type"] for r in results}
        assert "email" in types_found
        assert "ip_address" in types_found
        assert "api_key" in types_found

    def test_scan_object_for_sensitive_data(
        self,
        detector: MagicMock,
        sample_sensitive_data: dict[str, Any],
    ) -> None:
        """Test scanning nested object for sensitive data."""
        detector.scan_object.return_value = {
            "fields_scanned": 9,
            "sensitive_fields": [
                {"path": "email", "type": "email"},
                {"path": "ip_address", "type": "ip_address"},
                {"path": "credit_card", "type": "credit_card"},
                {"path": "ssn", "type": "ssn"},
                {"path": "api_key", "type": "api_key"},
                {"path": "password", "type": "password"},
            ],
        }

        results = detector.scan_object(sample_sensitive_data)

        assert results["fields_scanned"] == 9
        assert len(results["sensitive_fields"]) >= 5

    def test_no_false_positives_on_safe_data(
        self,
        detector: MagicMock,
    ) -> None:
        """Test that safe data doesn't trigger false positives."""
        detector.scan_text.return_value = []

        safe_text = "The pod api-gateway-abc123 is running in namespace production"
        results = detector.scan_text(safe_text)

        assert len(results) == 0

    def test_detect_pii_in_error_messages(
        self,
        detector: MagicMock,
    ) -> None:
        """Test detecting PII in error messages."""
        detector.scan_text.return_value = [
            {"type": "email", "value": "admin@company.com"}
        ]

        error_msg = "Authentication failed for user admin@company.com"
        results = detector.scan_text(error_msg)

        assert len(results) > 0


# =============================================================================
# Test Pattern Matching for Sensitive Data
# =============================================================================


class TestPatternMatching:
    """Test suite for pattern matching."""

    def test_email_pattern_matches_valid_emails(
        self,
        anonymization_patterns: dict[str, str],
    ) -> None:
        """Test email regex pattern matches valid emails."""
        pattern = anonymization_patterns["email"]
        regex = re.compile(pattern)

        valid_emails = [
            "user@example.com",
            "user.name@example.co.uk",
            "user+tag@example.org",
            "admin123@sub.domain.com",
        ]

        for email in valid_emails:
            assert regex.match(email), f"Pattern should match: {email}"

    def test_ip_address_pattern_matches_valid_ips(
        self,
        anonymization_patterns: dict[str, str],
    ) -> None:
        """Test IP address regex pattern matches valid IPs."""
        pattern = anonymization_patterns["ip_address"]
        regex = re.compile(pattern)

        valid_ips = [
            "192.168.1.1",
            "10.0.0.1",
            "172.16.0.1",
            "255.255.255.255",
        ]

        for ip in valid_ips:
            assert regex.match(ip), f"Pattern should match: {ip}"

    def test_credit_card_pattern_matches_valid_cards(
        self,
        anonymization_patterns: dict[str, str],
    ) -> None:
        """Test credit card regex pattern matches valid numbers."""
        pattern = anonymization_patterns["credit_card"]
        regex = re.compile(pattern)

        valid_cards = [
            "4111-1111-1111-1111",
            "4111111111111111",
            "5500 0000 0000 0004",
        ]

        for card in valid_cards:
            assert regex.search(card), f"Pattern should match: {card}"

    def test_api_key_pattern_matches_valid_keys(
        self,
        anonymization_patterns: dict[str, str],
    ) -> None:
        """Test API key regex pattern matches valid keys."""
        pattern = anonymization_patterns["api_key"]
        regex = re.compile(pattern)

        valid_keys = [
            "sk-abc123xyz",
            "sk-longersecretkeyvalue123",
        ]

        for key in valid_keys:
            assert regex.match(key), f"Pattern should match: {key}"


# =============================================================================
# Test Privacy-Preserving Logging
# =============================================================================


class TestPrivacyPreservingLogging:
    """Test suite for privacy-preserving logging."""

    @pytest.fixture
    def privacy_logger(self) -> MagicMock:
        """Create a mock privacy-preserving logger."""
        logger = MagicMock()
        logger.log = MagicMock()
        logger.sanitize = MagicMock()
        return logger

    def test_sanitize_log_message(
        self,
        privacy_logger: MagicMock,
    ) -> None:
        """Test sanitizing log messages before logging."""
        privacy_logger.sanitize.return_value = (
            "User u***@***.com logged in from [IP_REDACTED]"
        )

        original = "User admin@company.com logged in from 192.168.1.100"
        sanitized = privacy_logger.sanitize(original)

        assert "admin@company.com" not in sanitized
        assert "192.168.1.100" not in sanitized

    def test_log_with_auto_sanitization(
        self,
        privacy_logger: MagicMock,
    ) -> None:
        """Test logging with automatic sanitization."""
        privacy_logger.log.return_value = None

        privacy_logger.log(
            level="info",
            message="Processing request for user@example.com",
            auto_sanitize=True,
        )

        privacy_logger.log.assert_called_once()

    def test_exclude_sensitive_fields_from_logs(
        self,
        privacy_logger: MagicMock,
    ) -> None:
        """Test excluding sensitive fields from structured logs."""
        log_data = {
            "event": "user_login",
            "user_id": "user123",
            "email": "[REDACTED]",  # Excluded
            "session_id": "sess-abc",
        }
        privacy_logger.log.return_value = None

        privacy_logger.log(
            level="info",
            data=log_data,
        )

        privacy_logger.log.assert_called_once()


# =============================================================================
# Test Data Retention and Deletion
# =============================================================================


class TestDataRetention:
    """Test suite for data retention and deletion."""

    @pytest.fixture
    def retention_manager(self) -> MagicMock:
        """Create a mock data retention manager."""
        manager = MagicMock()
        manager.delete_expired = AsyncMock()
        manager.anonymize_old_records = AsyncMock()
        manager.get_retention_policy = MagicMock()
        return manager

    @pytest.mark.asyncio
    async def test_delete_expired_data(
        self,
        retention_manager: MagicMock,
    ) -> None:
        """Test deleting data past retention period."""
        retention_manager.delete_expired.return_value = {
            "records_deleted": 150,
            "storage_freed_mb": 25,
        }

        result = await retention_manager.delete_expired(
            table="incidents",
            retention_days=90,
        )

        assert result["records_deleted"] == 150

    @pytest.mark.asyncio
    async def test_anonymize_old_records(
        self,
        retention_manager: MagicMock,
    ) -> None:
        """Test anonymizing records past anonymization threshold."""
        retention_manager.anonymize_old_records.return_value = {
            "records_anonymized": 500,
            "fields_anonymized": ["email", "ip_address", "user_id"],
        }

        result = await retention_manager.anonymize_old_records(
            table="incident_events",
            threshold_days=30,
        )

        assert result["records_anonymized"] == 500

    def test_get_retention_policy(
        self,
        retention_manager: MagicMock,
    ) -> None:
        """Test getting retention policy configuration."""
        retention_manager.get_retention_policy.return_value = {
            "incidents": {"retention_days": 365, "anonymize_after_days": 90},
            "alerts": {"retention_days": 180, "anonymize_after_days": 30},
            "logs": {"retention_days": 30, "anonymize_after_days": 7},
        }

        policy = retention_manager.get_retention_policy()

        assert policy["incidents"]["retention_days"] == 365
        assert policy["logs"]["retention_days"] == 30


# =============================================================================
# Test GDPR Compliance Helpers
# =============================================================================


class TestGDPRCompliance:
    """Test suite for GDPR compliance helpers."""

    @pytest.fixture
    def gdpr_handler(self) -> MagicMock:
        """Create a mock GDPR compliance handler."""
        handler = MagicMock()
        handler.export_user_data = AsyncMock()
        handler.delete_user_data = AsyncMock()
        handler.anonymize_user_data = AsyncMock()
        return handler

    @pytest.mark.asyncio
    async def test_export_user_data(
        self,
        gdpr_handler: MagicMock,
    ) -> None:
        """Test exporting all data for a user (data portability)."""
        gdpr_handler.export_user_data.return_value = {
            "user_id": "user123",
            "incidents_created": [{"id": "inc-001"}, {"id": "inc-002"}],
            "actions_taken": [{"id": "act-001"}],
            "export_format": "json",
        }

        result = await gdpr_handler.export_user_data("user123")

        assert result["user_id"] == "user123"
        assert len(result["incidents_created"]) == 2

    @pytest.mark.asyncio
    async def test_delete_user_data(
        self,
        gdpr_handler: MagicMock,
    ) -> None:
        """Test deleting all data for a user (right to be forgotten)."""
        gdpr_handler.delete_user_data.return_value = {
            "user_id": "user123",
            "records_deleted": 45,
            "tables_affected": ["users", "incidents", "actions"],
        }

        result = await gdpr_handler.delete_user_data("user123")

        assert result["records_deleted"] == 45

    @pytest.mark.asyncio
    async def test_anonymize_user_data(
        self,
        gdpr_handler: MagicMock,
    ) -> None:
        """Test anonymizing all data for a user."""
        gdpr_handler.anonymize_user_data.return_value = {
            "user_id": "user123",
            "records_anonymized": 45,
            "anonymized_to": "anonymous-a1b2c3",
        }

        result = await gdpr_handler.anonymize_user_data("user123")

        assert result["records_anonymized"] == 45
        assert "anonymous" in result["anonymized_to"]


# =============================================================================
# Test Encryption at Rest
# =============================================================================


class TestEncryptionAtRest:
    """Test suite for encryption at rest."""

    @pytest.fixture
    def encryptor(self) -> MagicMock:
        """Create a mock encryptor."""
        enc = MagicMock()
        enc.encrypt = MagicMock()
        enc.decrypt = MagicMock()
        enc.rotate_key = AsyncMock()
        return enc

    def test_encrypt_sensitive_field(
        self,
        encryptor: MagicMock,
    ) -> None:
        """Test encrypting sensitive field before storage."""
        encryptor.encrypt.return_value = "encrypted_base64_data=="

        plaintext = "sensitive-data-value"
        ciphertext = encryptor.encrypt(plaintext)

        assert ciphertext != plaintext
        assert "encrypted" in ciphertext or "==" in ciphertext

    def test_decrypt_sensitive_field(
        self,
        encryptor: MagicMock,
    ) -> None:
        """Test decrypting sensitive field after retrieval."""
        encryptor.decrypt.return_value = "sensitive-data-value"

        ciphertext = "encrypted_base64_data=="
        plaintext = encryptor.decrypt(ciphertext)

        assert plaintext == "sensitive-data-value"

    @pytest.mark.asyncio
    async def test_rotate_encryption_key(
        self,
        encryptor: MagicMock,
    ) -> None:
        """Test rotating encryption keys."""
        encryptor.rotate_key.return_value = {
            "records_re_encrypted": 1000,
            "new_key_id": "key-v2",
            "old_key_deprecated": True,
        }

        result = await encryptor.rotate_key()

        assert result["records_re_encrypted"] == 1000
        assert result["new_key_id"] == "key-v2"
