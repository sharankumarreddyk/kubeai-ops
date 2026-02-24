"""Standalone Slack notifier with rich Block Kit messages for incident notifications.

This module provides a simplified, standalone interface for sending incident
notifications to Slack with rich formatting, action buttons, and severity indicators.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


class IncidentSeverity(str, Enum):
    """Incident severity levels."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


# Severity to emoji and color mapping
SEVERITY_CONFIG: dict[IncidentSeverity, dict[str, str]] = {
    IncidentSeverity.CRITICAL: {
        "emoji": ":rotating_light:",
        "color": "#dc3545",
        "label": "CRITICAL",
    },
    IncidentSeverity.HIGH: {
        "emoji": ":warning:",
        "color": "#fd7e14",
        "label": "HIGH",
    },
    IncidentSeverity.MEDIUM: {
        "emoji": ":large_yellow_circle:",
        "color": "#ffc107",
        "label": "MEDIUM",
    },
    IncidentSeverity.LOW: {
        "emoji": ":information_source:",
        "color": "#17a2b8",
        "label": "LOW",
    },
    IncidentSeverity.INFO: {
        "emoji": ":speech_balloon:",
        "color": "#6c757d",
        "label": "INFO",
    },
}


@dataclass
class AffectedService:
    """Information about a service affected by an incident."""

    name: str
    namespace: str | None = None
    status: str | None = None
    error_rate: float | None = None
    latency_p99: float | None = None


@dataclass
class RootCauseAnalysis:
    """AI-generated root cause analysis."""

    summary: str
    confidence: float  # 0.0 to 1.0
    details: str | None = None
    evidence: list[str] = field(default_factory=list)
    related_metrics: list[str] = field(default_factory=list)


@dataclass
class RecommendedAction:
    """A recommended remediation action."""

    action_id: str
    action_type: str
    description: str
    target_resource: str
    target_namespace: str | None = None
    is_recommended: bool = False
    requires_approval: bool = True
    estimated_impact: str | None = None


@dataclass
class IncidentNotification:
    """Complete incident notification payload."""

    incident_id: str
    title: str
    description: str
    severity: IncidentSeverity
    status: str = "open"
    source: str = "ai-incident-agent"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Affected resources
    affected_services: list[AffectedService] = field(default_factory=list)

    # AI analysis
    root_cause: RootCauseAnalysis | None = None
    recommended_actions: list[RecommendedAction] = field(default_factory=list)

    # Additional context
    metrics_summary: dict[str, Any] = field(default_factory=dict)
    log_samples: list[str] = field(default_factory=list)
    related_incidents: list[str] = field(default_factory=list)

    # Links
    dashboard_url: str | None = None
    runbook_url: str | None = None
    alert_urls: list[str] = field(default_factory=list)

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


class SlackNotifier:
    """Sends rich incident notifications to Slack using Block Kit."""

    def __init__(
        self,
        webhook_url: str | None = None,
        bot_token: str | None = None,
        default_channel: str | None = None,
        app_name: str = "AI Incident Agent",
    ) -> None:
        """Initialize the Slack notifier.

        Args:
            webhook_url: Slack incoming webhook URL
            bot_token: Slack bot token for API access
            default_channel: Default channel for notifications
            app_name: Application name shown in messages
        """
        self.webhook_url = webhook_url
        self.bot_token = bot_token
        self.default_channel = default_channel
        self.app_name = app_name

        # Track sent messages for updates
        self._message_registry: dict[str, dict[str, str]] = {}

        self.logger = logger.bind(component="slack_notifier")

    async def send_incident(
        self,
        notification: IncidentNotification,
        channel: str | None = None,
    ) -> SlackNotificationResult:
        """Send an incident notification to Slack.

        Args:
            notification: Incident notification payload
            channel: Target channel (overrides default)

        Returns:
            SlackNotificationResult with delivery details
        """
        target_channel = channel or self.default_channel

        # Build rich message blocks
        blocks = self._build_incident_blocks(notification)
        attachments = self._build_severity_attachment(notification.severity)

        # Send the message
        result = await self._send_message(blocks, attachments, target_channel)

        if result["success"]:
            # Store message reference for updates
            if "ts" in result:
                self._message_registry[notification.incident_id] = {
                    "ts": result["ts"],
                    "channel": result.get("channel", target_channel or ""),
                }

            self.logger.info(
                "Incident notification sent",
                incident_id=notification.incident_id,
                severity=notification.severity.value,
            )

            return SlackNotificationResult(
                success=True,
                message="Notification sent successfully",
                message_ts=result.get("ts"),
                channel=result.get("channel"),
            )
        else:
            self.logger.error(
                "Failed to send incident notification",
                incident_id=notification.incident_id,
                error=result.get("error"),
            )

            return SlackNotificationResult(
                success=False,
                message="Failed to send notification",
                error=result.get("error"),
            )

    async def send_update(
        self,
        incident_id: str,
        update_text: str,
        new_status: str | None = None,
    ) -> SlackNotificationResult:
        """Send an update for an existing incident.

        Args:
            incident_id: ID of the incident to update
            update_text: Update message
            new_status: New status if changed

        Returns:
            SlackNotificationResult
        """
        blocks = self._build_update_blocks(incident_id, update_text, new_status)

        # Try to thread the update
        thread_ts = None
        if incident_id in self._message_registry:
            thread_ts = self._message_registry[incident_id].get("ts")

        result = await self._send_message(blocks, thread_ts=thread_ts)

        return SlackNotificationResult(
            success=result["success"],
            message="Update sent" if result["success"] else "Failed to send update",
            message_ts=result.get("ts"),
            error=result.get("error"),
        )

    async def send_resolution(
        self,
        incident_id: str,
        resolution_summary: str,
        resolution_time: datetime | None = None,
        actions_taken: list[str] | None = None,
    ) -> SlackNotificationResult:
        """Send a resolution notification.

        Args:
            incident_id: ID of the resolved incident
            resolution_summary: Summary of the resolution
            resolution_time: When the incident was resolved
            actions_taken: List of actions that were taken

        Returns:
            SlackNotificationResult
        """
        blocks = self._build_resolution_blocks(
            incident_id, resolution_summary, resolution_time, actions_taken
        )

        # Try to thread the resolution
        thread_ts = None
        if incident_id in self._message_registry:
            thread_ts = self._message_registry[incident_id].get("ts")

        result = await self._send_message(blocks, thread_ts=thread_ts)

        # Clean up message registry
        if result["success"]:
            self._message_registry.pop(incident_id, None)

        return SlackNotificationResult(
            success=result["success"],
            message="Resolution sent" if result["success"] else "Failed to send resolution",
            message_ts=result.get("ts"),
            error=result.get("error"),
        )

    async def send_action_result(
        self,
        incident_id: str,
        action_type: str,
        action_result: str,
        success: bool,
        details: str | None = None,
    ) -> SlackNotificationResult:
        """Send notification about an executed action.

        Args:
            incident_id: Related incident ID
            action_type: Type of action executed
            action_result: Result summary
            success: Whether action succeeded
            details: Additional details

        Returns:
            SlackNotificationResult
        """
        emoji = ":white_check_mark:" if success else ":x:"
        status = "succeeded" if success else "failed"

        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"{emoji} *Action {status}:* `{action_type}`",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": action_result,
                },
            },
        ]

        if details:
            blocks.append({
                "type": "context",
                "elements": [
                    {"type": "mrkdwn", "text": details},
                ],
            })

        # Thread to incident if we have it
        thread_ts = None
        if incident_id in self._message_registry:
            thread_ts = self._message_registry[incident_id].get("ts")

        result = await self._send_message(blocks, thread_ts=thread_ts)

        return SlackNotificationResult(
            success=result["success"],
            message="Action result sent" if result["success"] else "Failed",
            message_ts=result.get("ts"),
            error=result.get("error"),
        )

    def _build_incident_blocks(
        self, notification: IncidentNotification
    ) -> list[dict[str, Any]]:
        """Build Block Kit blocks for the incident notification."""
        severity_config = SEVERITY_CONFIG.get(
            notification.severity, SEVERITY_CONFIG[IncidentSeverity.INFO]
        )

        blocks: list[dict[str, Any]] = []

        # Header with severity emoji
        blocks.append({
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{severity_config['emoji']} {notification.title}",
                "emoji": True,
            },
        })

        # Incident metadata section
        timestamp_unix = int(notification.timestamp.timestamp())
        blocks.append({
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Incident ID:*\n`{notification.incident_id}`",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Severity:*\n{severity_config['label']}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Status:*\n{notification.status.upper()}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Detected:*\n<!date^{timestamp_unix}^{{date_short}} {{time}}|{notification.timestamp.isoformat()}>",
                },
            ],
        })

        # Description
        blocks.append({"type": "divider"})
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Description:*\n{notification.description}",
            },
        })

        # Affected services
        if notification.affected_services:
            blocks.append(
                self._build_affected_services_section(notification.affected_services)
            )

        # Root cause analysis
        if notification.root_cause:
            blocks.append({"type": "divider"})
            blocks.append(self._build_root_cause_section(notification.root_cause))

        # Recommended actions with buttons
        if notification.recommended_actions:
            blocks.append({"type": "divider"})
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*:wrench: Recommended Actions:*",
                },
            })
            blocks.extend(
                self._build_action_sections(notification.recommended_actions)
            )

        # Log samples
        if notification.log_samples:
            blocks.append({"type": "divider"})
            log_text = "\n".join(
                f"```{log}```" for log in notification.log_samples[:3]
            )
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Recent Error Logs:*\n{log_text}",
                },
            })

        # Links section
        links = self._build_links_section(notification)
        if links:
            blocks.append(links)

        # Footer
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Source: {notification.source} | {self.app_name}",
                }
            ],
        })

        return blocks

    def _build_affected_services_section(
        self, services: list[AffectedService]
    ) -> dict[str, Any]:
        """Build section for affected services."""
        lines = []
        for svc in services[:5]:
            parts = [f"- `{svc.name}`"]
            if svc.namespace:
                parts.append(f"({svc.namespace})")
            if svc.status:
                parts.append(f"- {svc.status}")
            if svc.error_rate is not None:
                parts.append(f"- Error Rate: {svc.error_rate:.1%}")
            if svc.latency_p99 is not None:
                parts.append(f"- P99: {svc.latency_p99:.0f}ms")
            lines.append(" ".join(parts))

        if len(services) > 5:
            lines.append(f"_...and {len(services) - 5} more services_")

        return {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "*Affected Services:*\n" + "\n".join(lines),
            },
        }

    def _build_root_cause_section(
        self, root_cause: RootCauseAnalysis
    ) -> dict[str, Any]:
        """Build section for root cause analysis."""
        confidence_pct = int(root_cause.confidence * 100)

        # Visual confidence indicator
        filled_squares = int(root_cause.confidence * 5)
        empty_squares = 5 - filled_squares
        confidence_bar = (
            ":large_green_square:" * filled_squares +
            ":white_large_square:" * empty_squares
        )

        text = f"*:brain: AI Root Cause Analysis:*\n{root_cause.summary}\n"
        text += f"\n*Confidence:* {confidence_bar} {confidence_pct}%"

        if root_cause.details:
            text += f"\n\n_{root_cause.details}_"

        if root_cause.evidence:
            text += "\n\n*Evidence:*"
            for evidence in root_cause.evidence[:3]:
                text += f"\n- {evidence}"

        return {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": text,
            },
        }

    def _build_action_sections(
        self, actions: list[RecommendedAction]
    ) -> list[dict[str, Any]]:
        """Build sections for recommended actions with buttons."""
        sections: list[dict[str, Any]] = []

        for action in actions[:3]:
            recommended_badge = " :star:" if action.is_recommended else ""
            approval_note = " _(requires approval)_" if action.requires_approval else ""

            text = (
                f"*{action.action_type}*{recommended_badge}\n"
                f"{action.description}{approval_note}\n"
                f"Target: `{action.target_resource}`"
            )

            if action.target_namespace:
                text += f" in `{action.target_namespace}`"

            if action.estimated_impact:
                text += f"\n_Impact: {action.estimated_impact}_"

            section: dict[str, Any] = {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": text,
                },
            }

            # Add action button
            if action.requires_approval:
                section["accessory"] = {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": ":white_check_mark: Approve",
                        "emoji": True,
                    },
                    "style": "primary",
                    "action_id": f"approve_{action.action_id}",
                    "value": action.action_id,
                    "confirm": {
                        "title": {"type": "plain_text", "text": "Approve Action"},
                        "text": {
                            "type": "mrkdwn",
                            "text": f"Are you sure you want to approve *{action.action_type}* on `{action.target_resource}`?",
                        },
                        "confirm": {"type": "plain_text", "text": "Approve"},
                        "deny": {"type": "plain_text", "text": "Cancel"},
                    },
                }
            else:
                section["accessory"] = {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": ":arrow_forward: Execute",
                        "emoji": True,
                    },
                    "action_id": f"execute_{action.action_id}",
                    "value": action.action_id,
                }

            sections.append(section)

        if len(actions) > 3:
            sections.append({
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"_+{len(actions) - 3} more actions available in dashboard_",
                    }
                ],
            })

        return sections

    def _build_links_section(
        self, notification: IncidentNotification
    ) -> dict[str, Any] | None:
        """Build links context section."""
        links = []

        if notification.dashboard_url:
            links.append(f"<{notification.dashboard_url}|:chart_with_upwards_trend: Dashboard>")
        if notification.runbook_url:
            links.append(f"<{notification.runbook_url}|:blue_book: Runbook>")
        for i, url in enumerate(notification.alert_urls[:2]):
            links.append(f"<{url}|:bell: Alert {i + 1}>")

        if not links:
            return None

        return {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": " | ".join(links)},
            ],
        }

    def _build_severity_attachment(
        self, severity: IncidentSeverity
    ) -> list[dict[str, Any]]:
        """Build color-coded attachment for severity."""
        severity_config = SEVERITY_CONFIG.get(
            severity, SEVERITY_CONFIG[IncidentSeverity.INFO]
        )

        return [
            {
                "color": severity_config["color"],
                "fallback": f"{severity_config['label']} incident",
            }
        ]

    def _build_update_blocks(
        self,
        incident_id: str,
        update_text: str,
        new_status: str | None,
    ) -> list[dict[str, Any]]:
        """Build blocks for an incident update."""
        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":arrows_counterclockwise: *Update for `{incident_id}`*",
                },
            },
        ]

        if new_status:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Status changed to:* {new_status.upper()}",
                },
            })

        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": update_text,
            },
        })

        timestamp_unix = int(datetime.now(timezone.utc).timestamp())
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Updated <!date^{timestamp_unix}^{{date_short}} {{time}}|now>",
                }
            ],
        })

        return blocks

    def _build_resolution_blocks(
        self,
        incident_id: str,
        resolution_summary: str,
        resolution_time: datetime | None,
        actions_taken: list[str] | None,
    ) -> list[dict[str, Any]]:
        """Build blocks for resolution notification."""
        resolved_at = resolution_time or datetime.now(timezone.utc)
        timestamp_unix = int(resolved_at.timestamp())

        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":white_check_mark: *Incident `{incident_id}` RESOLVED*",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Resolution Summary:*\n{resolution_summary}",
                },
            },
        ]

        if actions_taken:
            actions_text = "\n".join(f"- {action}" for action in actions_taken)
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Actions Taken:*\n{actions_text}",
                },
            })

        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Resolved <!date^{timestamp_unix}^{{date_short}} {{time}}|{resolved_at.isoformat()}>",
                }
            ],
        })

        return blocks

    async def _send_message(
        self,
        blocks: list[dict[str, Any]],
        attachments: list[dict[str, Any]] | None = None,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> dict[str, Any]:
        """Send message to Slack."""
        # Prefer bot token for API access
        if self.bot_token:
            return await self._send_via_api(blocks, attachments, channel, thread_ts)
        elif self.webhook_url:
            return await self._send_via_webhook(blocks, attachments, thread_ts)
        else:
            return {"success": False, "error": "No webhook URL or bot token configured"}

    async def _send_via_webhook(
        self,
        blocks: list[dict[str, Any]],
        attachments: list[dict[str, Any]] | None = None,
        thread_ts: str | None = None,
    ) -> dict[str, Any]:
        """Send via incoming webhook."""
        try:
            import aiohttp

            payload: dict[str, Any] = {"blocks": blocks}
            if attachments:
                payload["attachments"] = attachments
            if thread_ts:
                payload["thread_ts"] = thread_ts

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.webhook_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                ) as response:
                    if response.status == 200:
                        return {"success": True}
                    else:
                        text = await response.text()
                        return {"success": False, "error": f"HTTP {response.status}: {text}"}

        except ImportError:
            return {"success": False, "error": "aiohttp package not installed"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _send_via_api(
        self,
        blocks: list[dict[str, Any]],
        attachments: list[dict[str, Any]] | None = None,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> dict[str, Any]:
        """Send via Slack Web API."""
        try:
            import aiohttp

            target_channel = channel or self.default_channel
            if not target_channel:
                return {"success": False, "error": "No channel specified"}

            payload: dict[str, Any] = {
                "channel": target_channel,
                "blocks": blocks,
            }
            if attachments:
                payload["attachments"] = attachments
            if thread_ts:
                payload["thread_ts"] = thread_ts

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://slack.com/api/chat.postMessage",
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self.bot_token}",
                        "Content-Type": "application/json",
                    },
                ) as response:
                    data = await response.json()

                    if data.get("ok"):
                        return {
                            "success": True,
                            "ts": data.get("ts"),
                            "channel": data.get("channel"),
                        }
                    else:
                        return {
                            "success": False,
                            "error": data.get("error", "Unknown error"),
                        }

        except ImportError:
            return {"success": False, "error": "aiohttp package not installed"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def test_connection(self) -> tuple[bool, str]:
        """Test the Slack connection.

        Returns:
            Tuple of (success, message)
        """
        if self.bot_token:
            try:
                import aiohttp

                async with aiohttp.ClientSession() as session:
                    async with session.post(
                        "https://slack.com/api/auth.test",
                        headers={"Authorization": f"Bearer {self.bot_token}"},
                    ) as response:
                        data = await response.json()
                        if data.get("ok"):
                            return True, f"Connected as {data.get('user')} to {data.get('team')}"
                        else:
                            return False, f"Auth failed: {data.get('error')}"
            except Exception as e:
                return False, f"Connection test failed: {e}"

        elif self.webhook_url:
            return True, "Webhook URL configured (cannot verify without sending)"

        return False, "No credentials configured"
