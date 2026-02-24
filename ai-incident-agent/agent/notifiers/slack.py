"""Slack notifier with rich Block Kit messages."""

import asyncio
from datetime import datetime, timezone
from typing import Any

import structlog

from .base import (
    AffectedService,
    BaseNotifier,
    NotificationPayload,
    NotificationResult,
    NotificationStatus,
    RemediationAction,
    RootCause,
    Severity,
)

logger = structlog.get_logger(__name__)


# Severity to emoji/color mapping
SEVERITY_INDICATORS: dict[Severity, dict[str, str]] = {
    Severity.CRITICAL: {"emoji": ":rotating_light:", "color": "#dc3545"},
    Severity.HIGH: {"emoji": ":warning:", "color": "#fd7e14"},
    Severity.MEDIUM: {"emoji": ":large_yellow_circle:", "color": "#ffc107"},
    Severity.LOW: {"emoji": ":information_source:", "color": "#17a2b8"},
    Severity.INFO: {"emoji": ":speech_balloon:", "color": "#6c757d"},
}


class SlackNotifier(BaseNotifier):
    """Slack notifier using Block Kit for rich messages."""

    notifier_type: str = "slack"

    def __init__(
        self,
        webhook_url: str | None = None,
        bot_token: str | None = None,
        default_channel: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        """Initialize Slack notifier.

        Args:
            webhook_url: Slack incoming webhook URL
            bot_token: Slack bot token (for API access)
            default_channel: Default channel to post to
            config: Additional configuration
        """
        super().__init__(config)
        self.webhook_url = webhook_url or self.config.get("webhook_url")
        self.bot_token = bot_token or self.config.get("bot_token")
        self.default_channel = default_channel or self.config.get("default_channel")

        # Track message timestamps for updates
        self._message_ts: dict[str, str] = {}
        self._channel_map: dict[str, str] = {}

    async def validate_config(self) -> tuple[bool, str]:
        """Validate Slack configuration."""
        if not self.webhook_url and not self.bot_token:
            return False, "Either webhook_url or bot_token is required"
        return True, "Slack configuration valid"

    async def send(self, payload: NotificationPayload) -> NotificationResult:
        """Send an incident notification to Slack."""
        blocks = self._build_incident_blocks(payload)
        attachments = self._build_attachments(payload)

        try:
            if self.bot_token:
                result = await self._send_via_api(blocks, attachments, payload)
            else:
                result = await self._send_via_webhook(blocks, attachments)

            if result["success"]:
                # Store message timestamp for updates
                if "ts" in result:
                    self._message_ts[payload.incident_id] = result["ts"]
                if "channel" in result:
                    self._channel_map[payload.incident_id] = result["channel"]

            return self._create_result(
                success=result["success"],
                message="Notification sent to Slack" if result["success"] else result.get("error", "Failed"),
                delivery_id=result.get("ts"),
                response_data=result,
                error=result.get("error"),
            )

        except Exception as e:
            self.logger.error("Failed to send Slack notification", error=str(e))
            return self._create_result(
                success=False,
                message=f"Failed to send: {e}",
                error=str(e),
            )

    async def send_update(
        self,
        incident_id: str,
        update_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Send an update to an existing Slack message."""
        # If we have the original message TS, update it
        if incident_id in self._message_ts and self.bot_token:
            return await self._update_message(
                incident_id, update_message, payload
            )

        # Otherwise, send a new threaded message or standalone
        blocks = self._build_update_blocks(incident_id, update_message, payload)

        try:
            thread_ts = self._message_ts.get(incident_id)
            result = await self._send_via_webhook(blocks, thread_ts=thread_ts)

            return self._create_result(
                success=result["success"],
                message="Update sent to Slack" if result["success"] else result.get("error", "Failed"),
                delivery_id=result.get("ts"),
                response_data=result,
                error=result.get("error"),
            )

        except Exception as e:
            self.logger.error("Failed to send Slack update", error=str(e))
            return self._create_result(
                success=False,
                message=f"Failed to send update: {e}",
                error=str(e),
            )

    async def send_resolution(
        self,
        incident_id: str,
        resolution_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Send a resolution notification."""
        blocks = self._build_resolution_blocks(incident_id, resolution_message, payload)

        try:
            thread_ts = self._message_ts.get(incident_id)
            result = await self._send_via_webhook(blocks, thread_ts=thread_ts)

            return self._create_result(
                success=result["success"],
                message="Resolution sent to Slack" if result["success"] else result.get("error", "Failed"),
                delivery_id=result.get("ts"),
                response_data=result,
                error=result.get("error"),
            )

        except Exception as e:
            self.logger.error("Failed to send Slack resolution", error=str(e))
            return self._create_result(
                success=False,
                message=f"Failed to send resolution: {e}",
                error=str(e),
            )

    def _build_incident_blocks(self, payload: NotificationPayload) -> list[dict[str, Any]]:
        """Build Block Kit blocks for incident notification."""
        severity_info = SEVERITY_INDICATORS.get(
            payload.severity, SEVERITY_INDICATORS[Severity.INFO]
        )
        emoji = severity_info["emoji"]

        blocks: list[dict[str, Any]] = []

        # Header
        blocks.append({
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{emoji} {payload.title}",
                "emoji": True,
            },
        })

        # Incident metadata
        blocks.append({
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Incident ID:*\n`{payload.incident_id}`",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Severity:*\n{payload.severity.value.upper()}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Status:*\n{payload.status}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Time:*\n<!date^{int(payload.timestamp.timestamp())}^{{date_short}} {{time}}|{payload.timestamp.isoformat()}>",
                },
            ],
        })

        # Description
        blocks.append({"type": "divider"})
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Description:*\n{payload.description}",
            },
        })

        # Affected services
        if payload.affected_services:
            blocks.append(self._build_affected_services_block(payload.affected_services))

        # Root cause analysis
        if payload.root_cause:
            blocks.append(self._build_root_cause_block(payload.root_cause))

        # Recommended actions
        if payload.recommended_actions:
            blocks.append({"type": "divider"})
            blocks.append(self._build_actions_header_block())
            blocks.extend(self._build_action_blocks(payload.recommended_actions))

        # Links
        if payload.dashboard_url or payload.runbook_url:
            blocks.append(self._build_links_block(payload))

        # Context footer
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Source: {payload.source} | Powered by AI Incident Agent",
                }
            ],
        })

        return blocks

    def _build_affected_services_block(
        self, services: list[AffectedService]
    ) -> dict[str, Any]:
        """Build block for affected services."""
        service_lines = []
        for svc in services[:5]:  # Limit to 5 services
            namespace = f" ({svc.namespace})" if svc.namespace else ""
            status = f" - {svc.status}" if svc.status else ""
            service_lines.append(f"- `{svc.name}`{namespace}{status}")

        if len(services) > 5:
            service_lines.append(f"_...and {len(services) - 5} more_")

        return {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Affected Services:*\n" + "\n".join(service_lines),
            },
        }

    def _build_root_cause_block(self, root_cause: RootCause) -> dict[str, Any]:
        """Build block for root cause analysis."""
        confidence_pct = int(root_cause.confidence * 100)
        confidence_bar = self._build_confidence_bar(root_cause.confidence)

        text = f"*Root Cause Analysis:*\n{root_cause.summary}\n"
        text += f"Confidence: {confidence_bar} {confidence_pct}%"

        if root_cause.details:
            text += f"\n\n_{root_cause.details}_"

        return {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": text,
            },
        }

    def _build_confidence_bar(self, confidence: float) -> str:
        """Build a visual confidence bar."""
        filled = int(confidence * 5)
        empty = 5 - filled
        return ":large_green_square:" * filled + ":white_large_square:" * empty

    def _build_actions_header_block(self) -> dict[str, Any]:
        """Build header for actions section."""
        return {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "*Recommended Remediation Actions:*",
            },
        }

    def _build_action_blocks(
        self, actions: list[RemediationAction]
    ) -> list[dict[str, Any]]:
        """Build blocks for remediation actions with buttons."""
        blocks: list[dict[str, Any]] = []

        for action in actions[:3]:  # Limit to 3 actions
            recommended_badge = " :star:" if action.recommended else ""
            approval_note = " _(requires approval)_" if action.requires_approval else ""

            block: dict[str, Any] = {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f"*{action.action_type}*{recommended_badge}\n"
                        f"{action.description}{approval_note}\n"
                        f"Target: `{action.resource_name}`"
                    ),
                },
            }

            # Add action button
            if action.requires_approval:
                block["accessory"] = {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "Approve",
                        "emoji": True,
                    },
                    "style": "primary",
                    "action_id": f"approve_action_{action.action_id}",
                    "value": action.action_id,
                }
            else:
                block["accessory"] = {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "Execute",
                        "emoji": True,
                    },
                    "action_id": f"execute_action_{action.action_id}",
                    "value": action.action_id,
                }

            blocks.append(block)

        return blocks

    def _build_links_block(self, payload: NotificationPayload) -> dict[str, Any]:
        """Build block with relevant links."""
        links = []
        if payload.dashboard_url:
            links.append(f"<{payload.dashboard_url}|:chart_with_upwards_trend: Dashboard>")
        if payload.runbook_url:
            links.append(f"<{payload.runbook_url}|:blue_book: Runbook>")
        for i, url in enumerate(payload.alert_urls[:2]):
            links.append(f"<{url}|:bell: Alert {i + 1}>")

        return {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": " | ".join(links)},
            ],
        }

    def _build_update_blocks(
        self,
        incident_id: str,
        update_message: str,
        payload: NotificationPayload | None = None,
    ) -> list[dict[str, Any]]:
        """Build blocks for an incident update."""
        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":arrows_counterclockwise: *Update for incident `{incident_id}`*",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": update_message,
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Updated at <!date^{int(datetime.now(timezone.utc).timestamp())}^{{date_short}} {{time}}|{datetime.now(timezone.utc).isoformat()}>",
                    }
                ],
            },
        ]

        return blocks

    def _build_resolution_blocks(
        self,
        incident_id: str,
        resolution_message: str,
        payload: NotificationPayload | None = None,
    ) -> list[dict[str, Any]]:
        """Build blocks for resolution notification."""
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
                    "text": f"*Resolution:*\n{resolution_message}",
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Resolved at <!date^{int(datetime.now(timezone.utc).timestamp())}^{{date_short}} {{time}}|{datetime.now(timezone.utc).isoformat()}>",
                    }
                ],
            },
        ]

        return blocks

    def _build_attachments(self, payload: NotificationPayload) -> list[dict[str, Any]]:
        """Build message attachments for color coding."""
        severity_info = SEVERITY_INDICATORS.get(
            payload.severity, SEVERITY_INDICATORS[Severity.INFO]
        )

        return [
            {
                "color": severity_info["color"],
                "fallback": f"{payload.severity.value.upper()}: {payload.title}",
            }
        ]

    async def _send_via_webhook(
        self,
        blocks: list[dict[str, Any]],
        attachments: list[dict[str, Any]] | None = None,
        thread_ts: str | None = None,
    ) -> dict[str, Any]:
        """Send message via incoming webhook."""
        if not self.webhook_url:
            return {"success": False, "error": "Webhook URL not configured"}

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
            return {"success": False, "error": "aiohttp package required"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _send_via_api(
        self,
        blocks: list[dict[str, Any]],
        attachments: list[dict[str, Any]] | None = None,
        payload: NotificationPayload | None = None,
    ) -> dict[str, Any]:
        """Send message via Slack API."""
        if not self.bot_token:
            return {"success": False, "error": "Bot token not configured"}

        try:
            import aiohttp

            channel = self.default_channel
            if payload and payload.labels.get("slack_channel"):
                channel = payload.labels["slack_channel"]

            if not channel:
                return {"success": False, "error": "No channel specified"}

            api_payload: dict[str, Any] = {
                "channel": channel,
                "blocks": blocks,
            }
            if attachments:
                api_payload["attachments"] = attachments

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://slack.com/api/chat.postMessage",
                    json=api_payload,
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
                        return {"success": False, "error": data.get("error", "Unknown error")}

        except ImportError:
            return {"success": False, "error": "aiohttp package required"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _update_message(
        self,
        incident_id: str,
        update_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Update an existing Slack message."""
        if not self.bot_token:
            return self._create_result(
                success=False,
                message="Bot token required for message updates",
                error="Bot token not configured",
            )

        message_ts = self._message_ts.get(incident_id)
        channel = self._channel_map.get(incident_id)

        if not message_ts or not channel:
            # Fall back to sending a new message
            return await self.send_update(incident_id, update_message, payload)

        try:
            import aiohttp

            # Build updated blocks
            if payload:
                blocks = self._build_incident_blocks(payload)
            else:
                blocks = self._build_update_blocks(incident_id, update_message, payload)

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://slack.com/api/chat.update",
                    json={
                        "channel": channel,
                        "ts": message_ts,
                        "blocks": blocks,
                    },
                    headers={
                        "Authorization": f"Bearer {self.bot_token}",
                        "Content-Type": "application/json",
                    },
                ) as response:
                    data = await response.json()
                    if data.get("ok"):
                        return self._create_result(
                            success=True,
                            message="Message updated",
                            delivery_id=data.get("ts"),
                        )
                    else:
                        return self._create_result(
                            success=False,
                            message=f"Update failed: {data.get('error')}",
                            error=data.get("error"),
                        )

        except ImportError:
            return self._create_result(
                success=False,
                message="aiohttp package required",
                error="aiohttp not installed",
            )
        except Exception as e:
            return self._create_result(
                success=False,
                message=f"Update failed: {e}",
                error=str(e),
            )

    async def test_connection(self) -> tuple[bool, str]:
        """Test Slack connection."""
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
                            return True, f"Connected as {data.get('user')}"
                        else:
                            return False, f"Auth failed: {data.get('error')}"

            except Exception as e:
                return False, f"Connection test failed: {e}"

        elif self.webhook_url:
            # Webhooks don't have a test endpoint
            return True, "Webhook URL configured (cannot verify)"

        return False, "No credentials configured"
