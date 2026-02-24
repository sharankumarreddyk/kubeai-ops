"""Tests for notification providers."""

import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import httpx

from app.services.email_provider import (
    EmailProvider,
    EmailSendError,
    MockEmailProvider,
    SMTPEmailProvider,
    SESEmailProvider,
)
from app.services.sms_provider import (
    MockSMSProvider,
    SMSSendError,
    TwilioSMSProvider,
    SNSSMSProvider,
)
from app.services.webhook_provider import WebhookProvider, WebhookSendError


class TestMockEmailProvider:
    """Tests for MockEmailProvider."""

    @pytest.mark.asyncio
    async def test_send_success(self, mock_email_provider: MockEmailProvider):
        """Test successful email send."""
        result = await mock_email_provider.send(
            to="test@example.com",
            subject="Test Subject",
            body="Test body",
        )

        assert result["status"] == "sent"
        assert result["provider"] == "mock"
        assert len(mock_email_provider.sent_emails) == 1
        assert mock_email_provider.sent_emails[0]["to"] == "test@example.com"

    @pytest.mark.asyncio
    async def test_send_with_html_body(self, mock_email_provider: MockEmailProvider):
        """Test sending email with HTML body."""
        result = await mock_email_provider.send(
            to="test@example.com",
            subject="Test",
            body="Plain text",
            html_body="<html><body>HTML content</body></html>",
        )

        assert result["status"] == "sent"
        assert mock_email_provider.sent_emails[0]["html_body"] is not None

    @pytest.mark.asyncio
    async def test_send_failure(self, mock_email_provider: MockEmailProvider):
        """Test email send failure."""
        mock_email_provider.set_should_fail(True, "Test failure")

        with pytest.raises(EmailSendError) as exc_info:
            await mock_email_provider.send(
                to="test@example.com",
                subject="Test",
                body="Test",
            )

        assert "Test failure" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_validate_email(self, mock_email_provider: MockEmailProvider):
        """Test email validation."""
        assert await mock_email_provider.validate_email("valid@example.com") is True
        assert await mock_email_provider.validate_email("invalid-email") is False
        assert await mock_email_provider.validate_email("") is False

    def test_clear_sent(self, mock_email_provider: MockEmailProvider):
        """Test clearing sent emails."""
        mock_email_provider.sent_emails = [{"to": "test@example.com"}]
        mock_email_provider.clear_sent()
        assert len(mock_email_provider.sent_emails) == 0


class TestSMTPEmailProvider:
    """Tests for SMTPEmailProvider."""

    @pytest.mark.asyncio
    async def test_send_success(self):
        """Test successful SMTP email send."""
        provider = SMTPEmailProvider(
            host="localhost",
            port=587,
            username="test",
            password="test",
        )

        with patch("smtplib.SMTP") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__ = MagicMock(return_value=mock_server)
            mock_smtp.return_value.__exit__ = MagicMock(return_value=None)

            result = await provider.send(
                to="test@example.com",
                subject="Test",
                body="Test body",
            )

            assert result["provider"] == "smtp"
            mock_server.sendmail.assert_called_once()


class TestMockSMSProvider:
    """Tests for MockSMSProvider."""

    @pytest.mark.asyncio
    async def test_send_success(self, mock_sms_provider: MockSMSProvider):
        """Test successful SMS send."""
        result = await mock_sms_provider.send(
            to="+1234567890",
            message="Test message",
        )

        assert result["status"] == "sent"
        assert result["provider"] == "mock"
        assert len(mock_sms_provider.sent_messages) == 1
        assert mock_sms_provider.sent_messages[0]["to"] == "+1234567890"

    @pytest.mark.asyncio
    async def test_send_failure(self, mock_sms_provider: MockSMSProvider):
        """Test SMS send failure."""
        mock_sms_provider.set_should_fail(True, "Test failure")

        with pytest.raises(SMSSendError) as exc_info:
            await mock_sms_provider.send(
                to="+1234567890",
                message="Test",
            )

        assert "Test failure" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_validate_phone(self, mock_sms_provider: MockSMSProvider):
        """Test phone number validation."""
        assert await mock_sms_provider.validate_phone("+1234567890") is True
        assert await mock_sms_provider.validate_phone("1234567890") is False
        assert await mock_sms_provider.validate_phone("+123") is False


class TestWebhookProvider:
    """Tests for WebhookProvider."""

    def test_generate_signature(self, webhook_provider: WebhookProvider):
        """Test HMAC signature generation."""
        payload = '{"test": "data"}'
        timestamp = 1234567890

        signature = webhook_provider.generate_signature(payload, timestamp)

        assert signature.startswith("v1=")
        assert len(signature) > 10

    def test_verify_signature(self, webhook_provider: WebhookProvider):
        """Test signature verification."""
        payload = '{"test": "data"}'
        timestamp = int(time.time())

        signature = webhook_provider.generate_signature(payload, timestamp)

        assert webhook_provider.verify_signature(payload, signature, timestamp) is True

    def test_verify_signature_expired(self, webhook_provider: WebhookProvider):
        """Test signature verification with expired timestamp."""
        payload = '{"test": "data"}'
        timestamp = int(time.time()) - 600  # 10 minutes ago

        signature = webhook_provider.generate_signature(payload, timestamp)

        assert webhook_provider.verify_signature(payload, signature, timestamp) is False

    def test_verify_signature_invalid(self, webhook_provider: WebhookProvider):
        """Test signature verification with invalid signature."""
        payload = '{"test": "data"}'
        timestamp = int(time.time())

        assert webhook_provider.verify_signature(payload, "invalid", timestamp) is False

    @pytest.mark.asyncio
    async def test_send_success(self, webhook_provider: WebhookProvider):
        """Test successful webhook send."""
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = "OK"
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client_class.return_value = mock_client

            result = await webhook_provider.send(
                url="https://example.com/webhook",
                payload={"event": "test"},
            )

            assert result["status"] == "sent"
            assert result["status_code"] == 200

    @pytest.mark.asyncio
    async def test_send_failure_with_retry(self, webhook_provider: WebhookProvider):
        """Test webhook send failure with retries."""
        webhook_provider.retry_base_delay = 0.01  # Fast retries for testing

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 500
            mock_response.text = "Internal Server Error"
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client_class.return_value = mock_client

            with pytest.raises(WebhookSendError) as exc_info:
                await webhook_provider.send(
                    url="https://example.com/webhook",
                    payload={"event": "test"},
                )

            assert exc_info.value.status_code == 500

    @pytest.mark.asyncio
    async def test_send_timeout(self, webhook_provider: WebhookProvider):
        """Test webhook send timeout."""
        webhook_provider.retry_base_delay = 0.01

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.post = AsyncMock(side_effect=httpx.TimeoutException("Timeout"))
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client_class.return_value = mock_client

            with pytest.raises(WebhookSendError) as exc_info:
                await webhook_provider.send(
                    url="https://example.com/webhook",
                    payload={"event": "test"},
                )

            assert "Timeout" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_validate_url(self, webhook_provider: WebhookProvider):
        """Test URL validation."""
        # Valid URLs
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_client.head = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client_class.return_value = mock_client

            assert await webhook_provider.validate_url("https://example.com/webhook") is True

    @pytest.mark.asyncio
    async def test_send_batch(self, webhook_provider: WebhookProvider):
        """Test batch webhook sending."""
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = "OK"
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client_class.return_value = mock_client

            webhooks = [
                {"url": "https://example.com/webhook1", "payload": {"event": "test1"}},
                {"url": "https://example.com/webhook2", "payload": {"event": "test2"}},
            ]

            results = await webhook_provider.send_batch(webhooks)

            assert len(results) == 2
            assert all(r["success"] for r in results)


class TestProviderSelection:
    """Tests for provider selection."""

    def test_email_provider_selection_mock(self):
        """Test mock email provider selection."""
        with patch("app.services.email_provider.settings") as mock_settings:
            mock_settings.email_provider = "mock"
            from app.services.email_provider import get_email_provider

            provider = get_email_provider()
            assert isinstance(provider, MockEmailProvider)

    def test_sms_provider_selection_mock(self):
        """Test mock SMS provider selection."""
        with patch("app.services.sms_provider.settings") as mock_settings:
            mock_settings.sms_provider = "mock"
            from app.services.sms_provider import get_sms_provider

            provider = get_sms_provider()
            assert isinstance(provider, MockSMSProvider)
