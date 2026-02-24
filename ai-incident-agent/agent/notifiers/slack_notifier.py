"""Production-ready Slack webhook notifier with rich Block Kit messages.

This module provides a robust Slack notification system with:
- Rich Block Kit formatting for beautiful messages
- Retry logic with exponential backoff for failed webhooks
- Rate limiting awareness to avoid Slack API throttling
- Graceful error handling that doesn't break incident processing
- Support for different notification types (created, updated, resolved, ai_analysis)
- Interactive buttons for future Slack interactivity
"""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import httpx
import structlog
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from ..config import Settings, get_settings

logger = structlog.get_logger(__name__)


class MessageType(str, Enum):
    """Types of Slack notifications."""

    INCIDENT_CREATED = "incident_created"
    INCIDENT_UPDATED = "incident_updated"
    INCIDENT_RESOLVED = "incident_resolved"
    AI_ANALYSIS_COMPLETE = "ai_analysis_complete"
    REMEDIATION_STARTED = "remediation_started"
    REMEDIATION_COMPLETED = "remediation_completed"


class Severity(str, Enum):
    """Incident severity levels with Slack formatting."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


# Severity configuration for Slack display
SEVERITY_CONFIG: dict[Severity, dict[str, str]] = {
    Severity.CRITICAL: {
        "emoji": ":rotating_light:",
        "color": "#dc3545",  # Red
        "label": "CRITICAL",
        "indicator": ":red_circle:",
    },
    Severity.HIGH: {
        "emoji": ":warning:",
        "color": "#fd7e14",  # Orange
        "label": "HIGH",
        "indicator": ":large_orange_circle:",
    },
    Severity.MEDIUM: {
        "emoji": ":large_yellow_circle:",
        "color": "#ffc107",  # Yellow
        "label": "MEDIUM",
        "indicator": ":large_yellow_circle:",
    },
    Severity.LOW: {
        "emoji": ":information_source:",
        "color": "#17a2b8",  # Blue
        "label": "LOW",
        "indicator": ":large_blue_circle:",
    },
    Severity.INFO: {
        "emoji": ":speech_balloon:",
        "color": "#6c757d",  # Gray
        "label": "INFO",
        "indicator": ":white_circle:",
    },
}


@dataclass
class SlackNotificationPayload:
    """Payload for Slack incident notifications."""

    incident_id: str
    title: str
    service: str
    severity: Severity
    status: str = "Open"
    description: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # AI Analysis results
    ai_analysis: str | None = None
    recommended_action: str | None = None
    root_cause: str | None = None
    confidence: float | None = None

    # Context
    affected_services: list[str] = field(default_factory=list)
    namespace: str | None = None
    pod_name: str | None = None
    alert_count: int = 1

    # Links
    dashboard_url: str | None = None
    runbook_url: str | None = None

    # Metadata
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class SlackNotificationResult:
    """Result of a Slack notification attempt."""

    success: bool
    message: str
    message_ts: str | None = None
    channel: str | None = None
    error: str | None = None
    retries: int = 0
    rate_limited: bool = False


class RateLimiter:
    """Simple rate limiter for Slack webhook calls."""

    def __init__(self, max_requests: int = 1, window_seconds: float = 1.0) -> None:
        """Initialize rate limiter.

        Args:
            max_requests: Maximum requests allowed in the window
            window_seconds: Time window in seconds
        """
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._request_times: list[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> bool:
        """Acquire permission to make a request.

        Returns:
            True if request is allowed, False if rate limited
        """
        async with self._lock:
            now = time.monotonic()

            # Remove expired timestamps
            self._request_times = [
                t for t in self._request_times
                if now - t < self.window_seconds
            ]

            if len(self._request_times) >= self.max_requests:
                return False

            self._request_times.append(now)
            return True

    async def wait_if_needed(self) -> None:
        """Wait until a request slot is available."""
        while not await self.acquire():
            await asyncio.sleep(0.1)


class SlackWebhookError(Exception):
    """Exception for Slack webhook errors."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_body: str | None = None,
        is_rate_limited: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body
        self.is_rate_limited = is_rate_limited


class SlackNotifier:
    """Production-ready Slack notifier using webhooks with Block Kit formatting.

    Features:
    - Rich Block Kit message formatting
    - Retry logic with exponential backoff
    - Rate limiting to avoid API throttling
    - Graceful error handling
    - Message threading for updates
    """

    def __init__(
        self,
        webhook_url: str | None = None,
        channel: str | None = None,
        enabled: bool | None = None,
        settings: Settings | None = None,
        max_retries: int = 3,
        timeout_seconds: float = 30.0,
    ) -> None:
        """Initialize the Slack notifier.

        Args:
            webhook_url: Slack incoming webhook URL
            channel: Default channel (optional, overrides webhook channel)
            enabled: Whether notifications are enabled
            settings: Application settings instance
            max_retries: Maximum retry attempts for failed webhooks
            timeout_seconds: HTTP request timeout
        """
        self._settings = settings or get_settings()

        self.webhook_url = webhook_url or self._settings.slack_webhook_url
        self.channel = channel or self._settings.slack_channel
        self.enabled = enabled if enabled is not None else self._settings.slack_enabled

        self.max_retries = max_retries
        self.timeout = timeout_seconds

        # Rate limiter: 1 request per second (Slack recommends max 1/sec for webhooks)
        self._rate_limiter = RateLimiter(max_requests=1, window_seconds=1.0)

        # Track message timestamps for threading
        self._message_registry: dict[str, dict[str, str]] = {}

        self._client: httpx.AsyncClient | None = None
        self.logger = logger.bind(component="slack_notifier")

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout),
                headers={"Content-Type": "application/json"},
            )
        return self._client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def notify_incident_created(
        self,
        payload: SlackNotificationPayload,
    ) -> SlackNotificationResult:
        """Send notification for a newly created incident.

        Args:
            payload: Incident notification payload

        Returns:
            SlackNotificationResult with delivery status
        """
        return await self._send_notification(
            payload=payload,
            message_type=MessageType.INCIDENT_CREATED,
        )

    async def notify_incident_updated(
        self,
        payload: SlackNotificationPayload,
        update_message: str,
    ) -> SlackNotificationResult:
        """Send notification for an incident update.

        Args:
            payload: Incident notification payload
            update_message: Description of the update

        Returns:
            SlackNotificationResult with delivery status
        """
        return await self._send_notification(
            payload=payload,
            message_type=MessageType.INCIDENT_UPDATED,
            extra_text=update_message,
            thread_to_original=True,
        )

    async def notify_incident_resolved(
        self,
        payload: SlackNotificationPayload,
        resolution_summary: str,
    ) -> SlackNotificationResult:
        """Send notification for a resolved incident.

        Args:
            payload: Incident notification payload
            resolution_summary: Summary of the resolution

        Returns:
            SlackNotificationResult with delivery status
        """
        result = await self._send_notification(
            payload=payload,
            message_type=MessageType.INCIDENT_RESOLVED,
            extra_text=resolution_summary,
            thread_to_original=True,
        )

        # Clean up message registry
        if result.success:
            self._message_registry.pop(payload.incident_id, None)

        return result

    async def notify_ai_analysis_complete(
        self,
        payload: SlackNotificationPayload,
    ) -> SlackNotificationResult:
        """Send notification when AI analysis is complete.

        Args:
            payload: Incident notification payload with AI analysis results

        Returns:
            SlackNotificationResult with delivery status
        """
        return await self._send_notification(
            payload=payload,
            message_type=MessageType.AI_ANALYSIS_COMPLETE,
            thread_to_original=True,
        )

    async def notify_remediation_executed(
        self,
        payload: SlackNotificationPayload,
        action_taken: str,
        success: bool,
    ) -> SlackNotificationResult:
        """Send notification about remediation execution.

        Args:
            payload: Incident notification payload
            action_taken: Description of the action taken
            success: Whether the remediation succeeded

        Returns:
            SlackNotificationResult with delivery status
        """
        message_type = (
            MessageType.REMEDIATION_COMPLETED if success
            else MessageType.REMEDIATION_STARTED
        )

        return await self._send_notification(
            payload=payload,
            message_type=message_type,
            extra_text=action_taken,
            extra_data={"remediation_success": success},
            thread_to_original=True,
        )

    async def _send_notification(
        self,
        payload: SlackNotificationPayload,
        message_type: MessageType,
        extra_text: str | None = None,
        extra_data: dict[str, Any] | None = None,
        thread_to_original: bool = False,
    ) -> SlackNotificationResult:
        """Send a notification to Slack.

        This method handles:
        - Checking if notifications are enabled
        - Building the appropriate message blocks
        - Rate limiting
        - Retry logic with exponential backoff
        - Error handling

        Args:
            payload: Notification payload
            message_type: Type of notification
            extra_text: Additional text for updates
            extra_data: Additional data for special message types
            thread_to_original: Whether to thread to the original incident message

        Returns:
            SlackNotificationResult with delivery status
        """
        if not self.enabled:
            self.logger.debug("Slack notifications disabled, skipping")
            return SlackNotificationResult(
                success=True,
                message="Notifications disabled",
            )

        if not self.webhook_url:
            self.logger.warning("Slack webhook URL not configured")
            return SlackNotificationResult(
                success=False,
                message="Webhook URL not configured",
                error="SLACK_WEBHOOK_URL not set",
            )

        # Build message blocks based on type
        blocks = self._build_blocks(payload, message_type, extra_text, extra_data)
        attachments = self._build_attachments(payload.severity)

        # Prepare webhook payload
        slack_payload: dict[str, Any] = {"blocks": blocks}
        if attachments:
            slack_payload["attachments"] = attachments

        # Add channel override if specified
        if self.channel:
            slack_payload["channel"] = self.channel

        # Thread to original message if requested and available
        thread_ts = None
        if thread_to_original and payload.incident_id in self._message_registry:
            thread_ts = self._message_registry[payload.incident_id].get("ts")
            if thread_ts:
                slack_payload["thread_ts"] = thread_ts

        # Send with retry logic
        retries = 0
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(self.max_retries),
                wait=wait_exponential(multiplier=1, min=1, max=10),
                retry=retry_if_exception_type(SlackWebhookError),
                reraise=True,
            ):
                with attempt:
                    retries = attempt.retry_state.attempt_number - 1

                    # Rate limiting
                    await self._rate_limiter.wait_if_needed()

                    # Send the request
                    result = await self._send_webhook(slack_payload)

                    # Store message reference for threading
                    if (
                        result.success
                        and message_type == MessageType.INCIDENT_CREATED
                        and result.message_ts
                    ):
                        self._message_registry[payload.incident_id] = {
                            "ts": result.message_ts,
                            "channel": result.channel or "",
                        }

                    result.retries = retries
                    return result

        except RetryError as e:
            self.logger.error(
                "Slack notification failed after retries",
                incident_id=payload.incident_id,
                message_type=message_type.value,
                retries=retries,
                error=str(e),
            )
            return SlackNotificationResult(
                success=False,
                message=f"Failed after {retries + 1} attempts",
                error=str(e),
                retries=retries,
            )

        except Exception as e:
            # Catch-all for unexpected errors - don't break incident processing
            self.logger.error(
                "Unexpected error sending Slack notification",
                incident_id=payload.incident_id,
                error=str(e),
                exc_info=True,
            )
            return SlackNotificationResult(
                success=False,
                message="Unexpected error",
                error=str(e),
                retries=retries,
            )

    async def _send_webhook(
        self,
        payload: dict[str, Any],
    ) -> SlackNotificationResult:
        """Send webhook request to Slack.

        Args:
            payload: Slack message payload

        Returns:
            SlackNotificationResult

        Raises:
            SlackWebhookError: If the request fails and should be retried
        """
        client = await self._get_client()

        try:
            response = await client.post(
                self.webhook_url,
                json=payload,
            )

            # Handle rate limiting
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After", "1")
                self.logger.warning(
                    "Slack rate limited",
                    retry_after=retry_after,
                )
                raise SlackWebhookError(
                    f"Rate limited, retry after {retry_after}s",
                    status_code=429,
                    is_rate_limited=True,
                )

            # Handle other errors
            if response.status_code != 200:
                response_text = response.text
                self.logger.warning(
                    "Slack webhook error",
                    status_code=response.status_code,
                    response=response_text[:500],
                )

                # Retry on server errors
                if response.status_code >= 500:
                    raise SlackWebhookError(
                        f"Server error: {response.status_code}",
                        status_code=response.status_code,
                        response_body=response_text,
                    )

                return SlackNotificationResult(
                    success=False,
                    message=f"HTTP {response.status_code}",
                    error=response_text[:500],
                )

            # Success!
            self.logger.info("Slack notification sent successfully")
            return SlackNotificationResult(
                success=True,
                message="Notification sent",
            )

        except httpx.TimeoutException as e:
            self.logger.warning("Slack webhook timeout", error=str(e))
            raise SlackWebhookError(f"Timeout: {e}")

        except httpx.NetworkError as e:
            self.logger.warning("Slack webhook network error", error=str(e))
            raise SlackWebhookError(f"Network error: {e}")

    def _build_blocks(
        self,
        payload: SlackNotificationPayload,
        message_type: MessageType,
        extra_text: str | None = None,
        extra_data: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Build Slack Block Kit blocks based on message type.

        Args:
            payload: Notification payload
            message_type: Type of notification
            extra_text: Additional text for updates
            extra_data: Additional data for special message types

        Returns:
            List of Block Kit blocks
        """
        if message_type == MessageType.INCIDENT_CREATED:
            return self._build_incident_created_blocks(payload)
        elif message_type == MessageType.INCIDENT_UPDATED:
            return self._build_incident_updated_blocks(payload, extra_text or "")
        elif message_type == MessageType.INCIDENT_RESOLVED:
            return self._build_incident_resolved_blocks(payload, extra_text or "")
        elif message_type == MessageType.AI_ANALYSIS_COMPLETE:
            return self._build_ai_analysis_blocks(payload)
        elif message_type in (
            MessageType.REMEDIATION_STARTED,
            MessageType.REMEDIATION_COMPLETED,
        ):
            success = (extra_data or {}).get("remediation_success", False)
            return self._build_remediation_blocks(payload, extra_text or "", success)
        else:
            return self._build_incident_created_blocks(payload)

    def _build_incident_created_blocks(
        self,
        payload: SlackNotificationPayload,
    ) -> list[dict[str, Any]]:
        """Build blocks for a new incident notification.

        Creates the rich formatted message as requested:
        - Header with alert emoji and incident ID
        - Service, severity, status fields
        - AI analysis section
        - Recommended action section
        - Interactive buttons
        """
        severity_config = SEVERITY_CONFIG.get(
            payload.severity, SEVERITY_CONFIG[Severity.INFO]
        )
        timestamp_unix = int(payload.timestamp.timestamp())

        blocks: list[dict[str, Any]] = []

        # Header
        blocks.append({
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{severity_config['emoji']} New Incident: {payload.incident_id}",
                "emoji": True,
            },
        })

        # Divider line (visual separator)
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": ":heavy_minus_sign:" * 15,
                }
            ],
        })

        # Service, Severity, Status fields
        blocks.append({
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Service:*\n{payload.service}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Severity:*\n{severity_config['indicator']} {severity_config['label']}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Status:*\n{payload.status}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Detected:*\n<!date^{timestamp_unix}^{{date_short}} {{time}}|{payload.timestamp.isoformat()}>",
                },
            ],
        })

        # Description if provided
        if payload.description:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Description:*\n{payload.description}",
                },
            })

        # AI Analysis section
        if payload.ai_analysis:
            blocks.append({"type": "divider"})
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":chart_with_upwards_trend: *AI Analysis:*\n{payload.ai_analysis}",
                },
            })

            # Confidence indicator if available
            if payload.confidence is not None:
                confidence_pct = int(payload.confidence * 100)
                filled = int(payload.confidence * 5)
                empty = 5 - filled
                confidence_bar = ":large_green_square:" * filled + ":white_large_square:" * empty
                blocks.append({
                    "type": "context",
                    "elements": [
                        {
                            "type": "mrkdwn",
                            "text": f"Confidence: {confidence_bar} {confidence_pct}%",
                        }
                    ],
                })

        # Recommended Action section
        if payload.recommended_action:
            blocks.append({"type": "divider"})
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":wrench: *Recommended Action:*\n{payload.recommended_action}",
                },
            })

        # Affected services context
        if payload.affected_services and len(payload.affected_services) > 1:
            services_text = ", ".join(f"`{s}`" for s in payload.affected_services[:5])
            if len(payload.affected_services) > 5:
                services_text += f" +{len(payload.affected_services) - 5} more"
            blocks.append({
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Affected: {services_text}",
                    }
                ],
            })

        # Interactive buttons (placeholders for future Slack interactivity)
        blocks.append({"type": "divider"})
        blocks.append({
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": ":chart_with_upwards_trend: View Dashboard",
                        "emoji": True,
                    },
                    "url": payload.dashboard_url or "https://dashboard.example.com",
                    "action_id": "view_dashboard",
                },
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": ":white_check_mark: Acknowledge",
                        "emoji": True,
                    },
                    "style": "primary",
                    "action_id": f"acknowledge_{payload.incident_id}",
                    "value": payload.incident_id,
                },
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": ":rotating_light: Escalate",
                        "emoji": True,
                    },
                    "style": "danger",
                    "action_id": f"escalate_{payload.incident_id}",
                    "value": payload.incident_id,
                },
            ],
        })

        # Footer
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"AI Incident Agent | Alert count: {payload.alert_count}",
                }
            ],
        })

        return blocks

    def _build_incident_updated_blocks(
        self,
        payload: SlackNotificationPayload,
        update_message: str,
    ) -> list[dict[str, Any]]:
        """Build blocks for an incident update."""
        timestamp_unix = int(datetime.now(timezone.utc).timestamp())

        return [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":arrows_counterclockwise: *Update for `{payload.incident_id}`*",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Status:* {payload.status}\n\n{update_message}",
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Updated <!date^{timestamp_unix}^{{date_short}} {{time}}|now>",
                    }
                ],
            },
        ]

    def _build_incident_resolved_blocks(
        self,
        payload: SlackNotificationPayload,
        resolution_summary: str,
    ) -> list[dict[str, Any]]:
        """Build blocks for a resolved incident."""
        timestamp_unix = int(datetime.now(timezone.utc).timestamp())

        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":white_check_mark: *Incident `{payload.incident_id}` RESOLVED*",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Service:* {payload.service}\n\n*Resolution:*\n{resolution_summary}",
                },
            },
        ]

        if payload.root_cause:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Root Cause:*\n{payload.root_cause}",
                },
            })

        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Resolved <!date^{timestamp_unix}^{{date_short}} {{time}}|now>",
                }
            ],
        })

        return blocks

    def _build_ai_analysis_blocks(
        self,
        payload: SlackNotificationPayload,
    ) -> list[dict[str, Any]]:
        """Build blocks for AI analysis completion."""
        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":brain: *AI Analysis Complete for `{payload.incident_id}`*",
                },
            },
        ]

        if payload.ai_analysis:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Analysis:*\n{payload.ai_analysis}",
                },
            })

        if payload.root_cause:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Root Cause:*\n{payload.root_cause}",
                },
            })

        if payload.recommended_action:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":wrench: *Recommended Action:*\n{payload.recommended_action}",
                },
            })

        # Confidence indicator
        if payload.confidence is not None:
            confidence_pct = int(payload.confidence * 100)
            filled = int(payload.confidence * 5)
            empty = 5 - filled
            confidence_bar = ":large_green_square:" * filled + ":white_large_square:" * empty
            blocks.append({
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Confidence: {confidence_bar} {confidence_pct}%",
                    }
                ],
            })

        return blocks

    def _build_remediation_blocks(
        self,
        payload: SlackNotificationPayload,
        action_taken: str,
        success: bool,
    ) -> list[dict[str, Any]]:
        """Build blocks for remediation notifications."""
        emoji = ":white_check_mark:" if success else ":warning:"
        status_text = "completed successfully" if success else "in progress"

        return [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"{emoji} *Remediation {status_text} for `{payload.incident_id}`*",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Action:*\n{action_taken}",
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Target: `{payload.service}`" + (
                            f" in `{payload.namespace}`" if payload.namespace else ""
                        ),
                    }
                ],
            },
        ]

    def _build_attachments(
        self,
        severity: Severity,
    ) -> list[dict[str, Any]]:
        """Build color-coded attachments based on severity."""
        severity_config = SEVERITY_CONFIG.get(severity, SEVERITY_CONFIG[Severity.INFO])

        return [
            {
                "color": severity_config["color"],
                "fallback": f"{severity_config['label']} incident",
            }
        ]

    async def test_connection(self) -> tuple[bool, str]:
        """Test the Slack webhook connection.

        Returns:
            Tuple of (success, message)
        """
        if not self.enabled:
            return False, "Slack notifications are disabled"

        if not self.webhook_url:
            return False, "Webhook URL not configured"

        # Note: Slack webhooks don't have a test endpoint
        # We can only verify the URL format
        if not self.webhook_url.startswith("https://hooks.slack.com/"):
            return False, "Invalid webhook URL format"

        return True, "Webhook URL configured (send test message to verify)"


# Factory function for easy instantiation
def create_slack_notifier(
    settings: Settings | None = None,
) -> SlackNotifier:
    """Create a SlackNotifier instance from settings.

    Args:
        settings: Optional settings instance

    Returns:
        Configured SlackNotifier instance
    """
    return SlackNotifier(settings=settings)
