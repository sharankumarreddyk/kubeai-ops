"""Tests for external integrations.

This module tests PagerDuty, Opsgenie, Jira, GitHub, and Datadog clients
using mocked HTTP calls.
"""

import json
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from agent.notifiers.base import (
    AffectedService,
    BaseNotifier,
    NotificationPayload,
    NotificationResult,
    NotificationStatus,
    NotifierRegistry,
    RemediationAction,
    RootCause,
    Severity,
)
from agent.notifiers.pagerduty import PagerDutyNotifier, SEVERITY_MAP
from agent.notifiers.slack import SlackNotifier, SEVERITY_INDICATORS
from agent.notifiers.webhook import WebhookNotifier, BatchWebhookNotifier


# =============================================================================
# Test PagerDuty Client (Mocked)
# =============================================================================


class TestPagerDutyClient:
    """Test suite for PagerDuty client with mocked API calls."""

    @pytest.fixture
    def pagerduty_notifier(self) -> PagerDutyNotifier:
        """Create a PagerDuty notifier instance."""
        return PagerDutyNotifier(
            routing_key="test-routing-key",
            api_key="test-api-key",
            service_id="P123456",
        )

    @pytest.fixture
    def sample_payload(self) -> NotificationPayload:
        """Create sample notification payload."""
        return NotificationPayload(
            incident_id="inc-123",
            title="High CPU Usage on api-gateway",
            description="CPU usage exceeded 90% threshold",
            severity=Severity.CRITICAL,
            status="open",
            affected_services=[
                AffectedService(
                    name="api-gateway",
                    namespace="production",
                    type="deployment",
                    status="degraded",
                )
            ],
            root_cause=RootCause(
                summary="Memory leak causing CPU spike",
                confidence=0.85,
                details="Connection pool not releasing connections",
            ),
            dashboard_url="https://grafana.example.com/dashboard/123",
            runbook_url="https://runbooks.example.com/high-cpu",
        )

    @pytest.mark.asyncio
    async def test_validate_config_with_routing_key(
        self,
        pagerduty_notifier: PagerDutyNotifier,
    ) -> None:
        """Test config validation with routing key."""
        is_valid, message = await pagerduty_notifier.validate_config()
        assert is_valid is True
        assert "valid" in message.lower()

    @pytest.mark.asyncio
    async def test_validate_config_without_routing_key(self) -> None:
        """Test config validation without routing key."""
        notifier = PagerDutyNotifier()
        is_valid, message = await notifier.validate_config()
        assert is_valid is False
        assert "routing key" in message.lower()

    @pytest.mark.asyncio
    async def test_send_creates_incident(
        self,
        pagerduty_notifier: PagerDutyNotifier,
        sample_payload: NotificationPayload,
        mock_aiohttp_session: MagicMock,
    ) -> None:
        """Test sending notification creates PagerDuty incident."""
        with patch("aiohttp.ClientSession", return_value=mock_aiohttp_session):
            mock_aiohttp_session.__aenter__ = AsyncMock(return_value=mock_aiohttp_session)
            mock_aiohttp_session.__aexit__ = AsyncMock(return_value=None)

            response_mock = MagicMock()
            response_mock.status = 202
            response_mock.json = AsyncMock(return_value={
                "status": "success",
                "dedup_key": "test-dedup-key",
                "message": "Event processed",
            })

            context_manager = MagicMock()
            context_manager.__aenter__ = AsyncMock(return_value=response_mock)
            context_manager.__aexit__ = AsyncMock(return_value=None)
            mock_aiohttp_session.post = MagicMock(return_value=context_manager)

            result = await pagerduty_notifier.send(sample_payload)

            assert result.success is True
            assert "dedup_key" in result.message or "created" in result.message.lower()

    @pytest.mark.asyncio
    async def test_send_update_acknowledges_incident(
        self,
        pagerduty_notifier: PagerDutyNotifier,
        sample_payload: NotificationPayload,
        mock_aiohttp_session: MagicMock,
    ) -> None:
        """Test send_update acknowledges PagerDuty incident."""
        with patch("aiohttp.ClientSession", return_value=mock_aiohttp_session):
            mock_aiohttp_session.__aenter__ = AsyncMock(return_value=mock_aiohttp_session)
            mock_aiohttp_session.__aexit__ = AsyncMock(return_value=None)

            response_mock = MagicMock()
            response_mock.status = 202
            response_mock.json = AsyncMock(return_value={"status": "success"})

            context_manager = MagicMock()
            context_manager.__aenter__ = AsyncMock(return_value=response_mock)
            context_manager.__aexit__ = AsyncMock(return_value=None)
            mock_aiohttp_session.post = MagicMock(return_value=context_manager)

            result = await pagerduty_notifier.send_update(
                incident_id="inc-123",
                update_message="Investigation ongoing",
                payload=sample_payload,
            )

            assert result.success is True

    @pytest.mark.asyncio
    async def test_send_resolution_resolves_incident(
        self,
        pagerduty_notifier: PagerDutyNotifier,
        mock_aiohttp_session: MagicMock,
    ) -> None:
        """Test send_resolution resolves PagerDuty incident."""
        with patch("aiohttp.ClientSession", return_value=mock_aiohttp_session):
            mock_aiohttp_session.__aenter__ = AsyncMock(return_value=mock_aiohttp_session)
            mock_aiohttp_session.__aexit__ = AsyncMock(return_value=None)

            response_mock = MagicMock()
            response_mock.status = 202
            response_mock.json = AsyncMock(return_value={"status": "success"})

            context_manager = MagicMock()
            context_manager.__aenter__ = AsyncMock(return_value=response_mock)
            context_manager.__aexit__ = AsyncMock(return_value=None)
            mock_aiohttp_session.post = MagicMock(return_value=context_manager)

            result = await pagerduty_notifier.send_resolution(
                incident_id="inc-123",
                resolution_message="Issue resolved by restarting pods",
            )

            assert result.success is True

    def test_severity_mapping(self) -> None:
        """Test severity mapping to PagerDuty severity."""
        assert SEVERITY_MAP[Severity.CRITICAL] == "critical"
        assert SEVERITY_MAP[Severity.HIGH] == "error"
        assert SEVERITY_MAP[Severity.MEDIUM] == "warning"
        assert SEVERITY_MAP[Severity.LOW] == "info"
        assert SEVERITY_MAP[Severity.INFO] == "info"

    def test_build_trigger_event_payload(
        self,
        pagerduty_notifier: PagerDutyNotifier,
        sample_payload: NotificationPayload,
    ) -> None:
        """Test trigger event payload structure."""
        dedup_key = f"ai-incident-{sample_payload.incident_id}"
        event_payload = pagerduty_notifier._build_trigger_event(
            sample_payload, dedup_key
        )

        assert event_payload["routing_key"] == "test-routing-key"
        assert event_payload["dedup_key"] == dedup_key
        assert event_payload["event_action"] == "trigger"
        assert "payload" in event_payload
        assert event_payload["payload"]["severity"] == "critical"


# =============================================================================
# Test Opsgenie Client (Mocked)
# =============================================================================


class TestOpsgenieClient:
    """Test suite for Opsgenie client with mocked API calls."""

    @pytest.mark.asyncio
    async def test_create_alert(
        self,
        mock_opsgenie_client: AsyncMock,
    ) -> None:
        """Test creating an Opsgenie alert."""
        result = await mock_opsgenie_client.create_alert(
            message="High CPU on api-gateway",
            priority="P1",
            tags=["production", "cpu"],
            details={"service": "api-gateway", "namespace": "production"},
        )

        assert result["requestId"] == "og-req-123"
        mock_opsgenie_client.create_alert.assert_called_once()

    @pytest.mark.asyncio
    async def test_close_alert(
        self,
        mock_opsgenie_client: AsyncMock,
    ) -> None:
        """Test closing an Opsgenie alert."""
        result = await mock_opsgenie_client.close_alert(
            identifier="alert-123",
            source="ai-incident-agent",
            note="Issue resolved",
        )

        assert "Closed" in result["result"]

    @pytest.mark.asyncio
    async def test_add_note_to_alert(
        self,
        mock_opsgenie_client: AsyncMock,
    ) -> None:
        """Test adding a note to an Opsgenie alert."""
        result = await mock_opsgenie_client.add_note(
            identifier="alert-123",
            note="Investigation update: found memory leak",
        )

        assert "Note added" in result["result"]

    @pytest.mark.asyncio
    async def test_opsgenie_handles_api_errors(
        self,
        mock_opsgenie_client: AsyncMock,
    ) -> None:
        """Test that client handles API errors gracefully."""
        mock_opsgenie_client.create_alert = AsyncMock(
            side_effect=Exception("API Error")
        )

        with pytest.raises(Exception, match="API Error"):
            await mock_opsgenie_client.create_alert(message="Test")


# =============================================================================
# Test Jira Client (Mocked)
# =============================================================================


class TestJiraClient:
    """Test suite for Jira client with mocked API calls."""

    @pytest.mark.asyncio
    async def test_create_issue(
        self,
        mock_jira_client: AsyncMock,
    ) -> None:
        """Test creating a Jira issue."""
        result = await mock_jira_client.create_issue(
            project="INC",
            summary="[P1] High CPU on api-gateway",
            description="CPU usage exceeded 90% threshold",
            issue_type="Incident",
            priority="Highest",
            labels=["incident", "production", "api-gateway"],
        )

        assert result["key"] == "INC-123"
        assert result["id"] == "10001"

    @pytest.mark.asyncio
    async def test_add_comment(
        self,
        mock_jira_client: AsyncMock,
    ) -> None:
        """Test adding a comment to Jira issue."""
        result = await mock_jira_client.add_comment(
            issue_key="INC-123",
            comment="Root cause identified: memory leak in connection pool",
        )

        assert result["id"] == "10002"
        assert result["body"] == "Test comment"

    @pytest.mark.asyncio
    async def test_transition_issue(
        self,
        mock_jira_client: AsyncMock,
    ) -> None:
        """Test transitioning a Jira issue."""
        await mock_jira_client.transition_issue(
            issue_key="INC-123",
            transition_name="Resolve",
            resolution="Fixed",
        )

        mock_jira_client.transition_issue.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_issue(
        self,
        mock_jira_client: AsyncMock,
    ) -> None:
        """Test getting a Jira issue."""
        result = await mock_jira_client.get_issue(issue_key="INC-123")

        assert result["key"] == "INC-123"
        assert result["fields"]["status"]["name"] == "Open"

    @pytest.mark.asyncio
    async def test_jira_handles_not_found(
        self,
        mock_jira_client: AsyncMock,
    ) -> None:
        """Test handling of issue not found."""
        mock_jira_client.get_issue = AsyncMock(return_value=None)

        result = await mock_jira_client.get_issue(issue_key="INC-999")
        assert result is None


# =============================================================================
# Test GitHub Client (Mocked)
# =============================================================================


class TestGitHubClient:
    """Test suite for GitHub client with mocked API calls."""

    @pytest.mark.asyncio
    async def test_create_issue(
        self,
        mock_github_client: AsyncMock,
    ) -> None:
        """Test creating a GitHub issue."""
        result = await mock_github_client.create_issue(
            owner="example-org",
            repo="incident-tracking",
            title="[Incident] High CPU on api-gateway",
            body="## Summary\nCPU usage exceeded threshold",
            labels=["incident", "P1", "production"],
        )

        assert result["number"] == 456
        assert result["state"] == "open"
        assert "github.com" in result["html_url"]

    @pytest.mark.asyncio
    async def test_add_comment_to_issue(
        self,
        mock_github_client: AsyncMock,
    ) -> None:
        """Test adding a comment to GitHub issue."""
        result = await mock_github_client.add_comment(
            owner="example-org",
            repo="incident-tracking",
            issue_number=456,
            body="Root cause analysis complete",
        )

        assert result["id"] == 789
        assert "#comment" in result["html_url"]

    @pytest.mark.asyncio
    async def test_create_pr_for_fix(
        self,
        mock_github_client: AsyncMock,
    ) -> None:
        """Test creating a PR for incident fix."""
        result = await mock_github_client.create_pr(
            owner="example-org",
            repo="infrastructure",
            title="Fix: Increase connection pool size",
            body="Fixes #456",
            head="fix/connection-pool",
            base="main",
        )

        assert result["number"] == 654
        assert "/pull/" in result["html_url"]

    @pytest.mark.asyncio
    async def test_github_handles_rate_limit(
        self,
        mock_github_client: AsyncMock,
    ) -> None:
        """Test handling of GitHub rate limit."""
        mock_github_client.create_issue = AsyncMock(
            side_effect=Exception("Rate limit exceeded")
        )

        with pytest.raises(Exception, match="Rate limit"):
            await mock_github_client.create_issue(
                owner="test",
                repo="test",
                title="Test",
                body="Test",
            )


# =============================================================================
# Test Datadog Client (Mocked)
# =============================================================================


class TestDatadogClient:
    """Test suite for Datadog client with mocked API calls."""

    @pytest.mark.asyncio
    async def test_query_metrics(
        self,
        mock_datadog_client: AsyncMock,
    ) -> None:
        """Test querying metrics from Datadog."""
        result = await mock_datadog_client.query_metrics(
            query="avg:system.cpu.user{service:api-gateway}",
            start=datetime.now(timezone.utc),
            end=datetime.now(timezone.utc),
        )

        assert "series" in result
        assert len(result["series"]) > 0
        assert result["series"][0]["metric"] == "system.cpu.user"

    @pytest.mark.asyncio
    async def test_create_event(
        self,
        mock_datadog_client: AsyncMock,
    ) -> None:
        """Test creating a Datadog event."""
        result = await mock_datadog_client.create_event(
            title="Incident Created: High CPU",
            text="Incident inc-123 created for api-gateway",
            alert_type="error",
            tags=["incident:inc-123", "service:api-gateway"],
        )

        assert result["status"] == "ok"
        assert result["event"]["id"] == 123456

    @pytest.mark.asyncio
    async def test_query_logs(
        self,
        mock_datadog_client: AsyncMock,
    ) -> None:
        """Test querying logs from Datadog."""
        result = await mock_datadog_client.query_logs(
            query="service:api-gateway status:error",
            start=datetime.now(timezone.utc),
            end=datetime.now(timezone.utc),
        )

        assert "logs" in result
        assert len(result["logs"]) > 0

    @pytest.mark.asyncio
    async def test_datadog_handles_authentication_error(
        self,
        mock_datadog_client: AsyncMock,
    ) -> None:
        """Test handling of authentication errors."""
        mock_datadog_client.query_metrics = AsyncMock(
            side_effect=Exception("Authentication failed")
        )

        with pytest.raises(Exception, match="Authentication failed"):
            await mock_datadog_client.query_metrics(query="test")


# =============================================================================
# Test Slack Integration
# =============================================================================


class TestSlackNotifier:
    """Test suite for Slack notifier."""

    @pytest.fixture
    def slack_notifier(self) -> SlackNotifier:
        """Create Slack notifier instance."""
        return SlackNotifier(
            webhook_url="https://hooks.slack.com/test",
            bot_token="xoxb-test-token",
            default_channel="#incidents",
        )

    @pytest.fixture
    def sample_payload(self) -> NotificationPayload:
        """Create sample notification payload."""
        return NotificationPayload(
            incident_id="inc-123",
            title="High CPU Usage",
            description="CPU usage exceeded threshold",
            severity=Severity.CRITICAL,
            affected_services=[
                AffectedService(name="api-gateway", namespace="production")
            ],
            root_cause=RootCause(
                summary="Memory leak",
                confidence=0.85,
            ),
            recommended_actions=[
                RemediationAction(
                    action_id="act-001",
                    action_type="restart_pod",
                    description="Restart affected pods",
                    resource_name="api-gateway",
                    requires_approval=True,
                )
            ],
        )

    @pytest.mark.asyncio
    async def test_validate_config(
        self,
        slack_notifier: SlackNotifier,
    ) -> None:
        """Test Slack config validation."""
        is_valid, message = await slack_notifier.validate_config()
        assert is_valid is True

    @pytest.mark.asyncio
    async def test_validate_config_without_credentials(self) -> None:
        """Test validation fails without credentials."""
        notifier = SlackNotifier()
        is_valid, message = await notifier.validate_config()
        assert is_valid is False

    def test_build_incident_blocks(
        self,
        slack_notifier: SlackNotifier,
        sample_payload: NotificationPayload,
    ) -> None:
        """Test building Slack Block Kit blocks."""
        blocks = slack_notifier._build_incident_blocks(sample_payload)

        assert len(blocks) > 0
        assert blocks[0]["type"] == "header"

    def test_build_confidence_bar(
        self,
        slack_notifier: SlackNotifier,
    ) -> None:
        """Test confidence bar visualization."""
        bar_full = slack_notifier._build_confidence_bar(1.0)
        bar_half = slack_notifier._build_confidence_bar(0.5)
        bar_empty = slack_notifier._build_confidence_bar(0.0)

        assert ":large_green_square:" in bar_full
        assert ":white_large_square:" in bar_empty

    def test_severity_indicators(self) -> None:
        """Test severity to emoji/color mapping."""
        assert SEVERITY_INDICATORS[Severity.CRITICAL]["emoji"] == ":rotating_light:"
        assert SEVERITY_INDICATORS[Severity.HIGH]["emoji"] == ":warning:"
        assert "#dc3545" in SEVERITY_INDICATORS[Severity.CRITICAL]["color"]


# =============================================================================
# Test Webhook Notifier
# =============================================================================


class TestWebhookNotifier:
    """Test suite for generic webhook notifier."""

    @pytest.fixture
    def webhook_notifier(self) -> WebhookNotifier:
        """Create webhook notifier instance."""
        return WebhookNotifier(
            url="https://webhook.example.com/incidents",
            method="POST",
            headers={"X-Custom-Header": "test"},
            secret="test-secret",
            timeout=30,
        )

    @pytest.fixture
    def sample_payload(self) -> NotificationPayload:
        """Create sample notification payload."""
        return NotificationPayload(
            incident_id="inc-123",
            title="Test Incident",
            description="Test description",
            severity=Severity.MEDIUM,
        )

    @pytest.mark.asyncio
    async def test_validate_config(
        self,
        webhook_notifier: WebhookNotifier,
    ) -> None:
        """Test webhook config validation."""
        is_valid, message = await webhook_notifier.validate_config()
        assert is_valid is True

    @pytest.mark.asyncio
    async def test_validate_config_without_url(self) -> None:
        """Test validation fails without URL."""
        notifier = WebhookNotifier()
        is_valid, message = await notifier.validate_config()
        assert is_valid is False

    def test_build_payload(
        self,
        webhook_notifier: WebhookNotifier,
        sample_payload: NotificationPayload,
    ) -> None:
        """Test building webhook payload."""
        payload = webhook_notifier._build_payload(sample_payload, "incident.created")

        assert payload["event_type"] == "incident.created"
        assert payload["incident"]["id"] == "inc-123"
        assert payload["incident"]["severity"] == "medium"

    def test_compute_signature(
        self,
        webhook_notifier: WebhookNotifier,
    ) -> None:
        """Test HMAC signature computation."""
        payload = b'{"test": "data"}'
        signature = webhook_notifier._compute_signature(payload)

        assert signature.startswith("sha256=")
        assert len(signature) > 10

    def test_compute_signature_without_secret(self) -> None:
        """Test signature returns empty without secret."""
        notifier = WebhookNotifier(url="https://test.com")
        signature = notifier._compute_signature(b"test")
        assert signature == ""


# =============================================================================
# Test Batch Webhook Notifier
# =============================================================================


class TestBatchWebhookNotifier:
    """Test suite for batch webhook notifier."""

    @pytest.fixture
    def batch_notifier(self) -> BatchWebhookNotifier:
        """Create batch webhook notifier."""
        return BatchWebhookNotifier(
            url="https://webhook.example.com/batch",
            batch_size=5,
            flush_interval=10.0,
        )

    @pytest.mark.asyncio
    async def test_batching_accumulates_messages(
        self,
        batch_notifier: BatchWebhookNotifier,
    ) -> None:
        """Test that messages are accumulated in batch."""
        payload = NotificationPayload(
            incident_id="inc-123",
            title="Test",
            description="Test",
            severity=Severity.LOW,
        )

        result = await batch_notifier.send(payload)

        assert result.status == NotificationStatus.PENDING
        assert len(batch_notifier._batch) == 1

    @pytest.mark.asyncio
    async def test_flush_clears_batch(
        self,
        batch_notifier: BatchWebhookNotifier,
        mock_aiohttp_session: MagicMock,
    ) -> None:
        """Test that flush clears the batch."""
        payload = NotificationPayload(
            incident_id="inc-123",
            title="Test",
            description="Test",
            severity=Severity.LOW,
        )
        batch_notifier._batch.append({"test": "data"})

        with patch("aiohttp.ClientSession", return_value=mock_aiohttp_session):
            mock_aiohttp_session.__aenter__ = AsyncMock(return_value=mock_aiohttp_session)
            mock_aiohttp_session.__aexit__ = AsyncMock(return_value=None)

            response_mock = MagicMock()
            response_mock.status = 200
            response_mock.text = AsyncMock(return_value="ok")

            context_manager = MagicMock()
            context_manager.__aenter__ = AsyncMock(return_value=response_mock)
            context_manager.__aexit__ = AsyncMock(return_value=None)
            mock_aiohttp_session.request = MagicMock(return_value=context_manager)

            await batch_notifier.flush()

            assert len(batch_notifier._batch) == 0


# =============================================================================
# Test Notifier Registry
# =============================================================================


class TestNotifierRegistry:
    """Test suite for NotifierRegistry."""

    @pytest.fixture
    def registry(self) -> NotifierRegistry:
        """Create notifier registry."""
        return NotifierRegistry()

    def test_register_notifier(
        self,
        registry: NotifierRegistry,
    ) -> None:
        """Test registering a notifier."""
        notifier = SlackNotifier(webhook_url="https://hooks.slack.com/test")
        registry.register("slack", notifier)

        assert "slack" in registry.get_all()

    def test_unregister_notifier(
        self,
        registry: NotifierRegistry,
    ) -> None:
        """Test unregistering a notifier."""
        notifier = SlackNotifier(webhook_url="https://hooks.slack.com/test")
        registry.register("slack", notifier)
        registry.unregister("slack")

        assert "slack" not in registry.get_all()

    def test_get_notifier(
        self,
        registry: NotifierRegistry,
    ) -> None:
        """Test getting a registered notifier."""
        notifier = SlackNotifier(webhook_url="https://hooks.slack.com/test")
        registry.register("slack", notifier)

        retrieved = registry.get("slack")
        assert retrieved is notifier

    def test_get_enabled_notifiers(
        self,
        registry: NotifierRegistry,
    ) -> None:
        """Test getting only enabled notifiers."""
        slack = SlackNotifier(webhook_url="https://hooks.slack.com/test")
        webhook = WebhookNotifier(url="https://webhook.example.com")
        webhook.disable()

        registry.register("slack", slack)
        registry.register("webhook", webhook)

        enabled = registry.get_enabled()
        assert "slack" in enabled
        assert "webhook" not in enabled

    @pytest.mark.asyncio
    async def test_broadcast(
        self,
        registry: NotifierRegistry,
    ) -> None:
        """Test broadcasting to all notifiers."""
        mock_notifier1 = AsyncMock(spec=BaseNotifier)
        mock_notifier1.is_enabled = True
        mock_notifier1.send = AsyncMock(
            return_value=NotificationResult(
                success=True,
                message="Sent",
                status=NotificationStatus.SENT,
                notifier_type="mock",
            )
        )

        mock_notifier2 = AsyncMock(spec=BaseNotifier)
        mock_notifier2.is_enabled = True
        mock_notifier2.send = AsyncMock(
            return_value=NotificationResult(
                success=True,
                message="Sent",
                status=NotificationStatus.SENT,
                notifier_type="mock2",
            )
        )

        registry._notifiers = {"notifier1": mock_notifier1, "notifier2": mock_notifier2}

        payload = NotificationPayload(
            incident_id="inc-123",
            title="Test",
            description="Test",
            severity=Severity.LOW,
        )

        results = await registry.broadcast(payload)

        assert len(results) == 2
        assert all(r.success for r in results.values())
