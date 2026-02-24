"""Discord bot integration with the main application."""

import asyncio
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import structlog

from .bot import KubeAIBot, create_discord_bot
from .formatters import format_incident_embed, format_notification_embed
from .views import IncidentActionsView
from .events import setup_events
from .interactions import setup_interactions

if TYPE_CHECKING:
    from ...config import Settings
    from ...models import Incident

logger = structlog.get_logger(__name__)


class DiscordIntegration:
    """Integration class for running Discord bot alongside the main application."""

    def __init__(self, settings: "Settings") -> None:
        """Initialize Discord integration.

        Args:
            settings: Application settings
        """
        self.settings = settings
        self.bot: KubeAIBot | None = None
        self._task: asyncio.Task | None = None
        self._running = False

        # Get Discord-specific settings
        self.token = getattr(settings, "discord_bot_token", None)
        self.enabled = getattr(settings, "discord_enabled", False) and self.token

        logger.info(
            "Discord integration initialized",
            enabled=self.enabled,
            has_token=bool(self.token),
        )

    async def start(self) -> None:
        """Start the Discord bot in a background task."""
        if not self.enabled:
            logger.info("Discord integration disabled, skipping start")
            return

        if self._running:
            logger.warning("Discord bot already running")
            return

        if not self.token:
            logger.error("Discord bot token not configured")
            return

        logger.info("Starting Discord bot")

        # Create bot instance
        self.bot = create_discord_bot(self.settings)

        # Set up event and interaction handlers
        setup_events(self.bot)
        setup_interactions(self.bot)

        # Start bot in background
        self._running = True
        self._task = asyncio.create_task(self._run_bot())

        # Wait for bot to be ready
        if self.bot:
            ready = await self.bot.wait_until_ready_with_timeout(timeout=30.0)
            if ready:
                logger.info("Discord bot started successfully")
            else:
                logger.warning("Discord bot did not become ready within timeout")

    async def _run_bot(self) -> None:
        """Run the bot with error handling."""
        if not self.bot or not self.token:
            return

        try:
            await self.bot.start(self.token)
        except asyncio.CancelledError:
            logger.info("Discord bot task cancelled")
        except Exception as e:
            logger.error("Discord bot error", error=str(e))
            self._running = False

    async def stop(self) -> None:
        """Stop the Discord bot gracefully."""
        if not self._running or not self.bot:
            return

        logger.info("Stopping Discord bot")

        try:
            await self.bot.graceful_shutdown()
        except Exception as e:
            logger.error("Error during Discord shutdown", error=str(e))

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        self._running = False
        logger.info("Discord bot stopped")

    async def send_incident_notification(
        self,
        incident: "Incident",
        notification_type: str = "created",
    ) -> bool:
        """Send an incident notification to Discord.

        Args:
            incident: Incident to notify about
            notification_type: Type of notification (created, updated, resolved)

        Returns:
            True if notification was sent successfully
        """
        if not self._running or not self.bot:
            return False

        try:
            # Convert incident to dict format expected by formatter
            incident_data = self._incident_to_dict(incident)

            # Create embed based on notification type
            if notification_type == "created":
                embed = format_incident_embed(incident_data)
                view = IncidentActionsView(incident.id, self.bot)
            elif notification_type == "resolved":
                embed = format_notification_embed(
                    title=f"\u2714\uFE0F Incident Resolved: {incident.title}",
                    description=f"Incident `{incident.id}` has been resolved.",
                    severity="success",
                    fields={
                        "Service": incident_data.get("service", "unknown"),
                        "Duration": self._format_duration(incident.get_duration_seconds()),
                    },
                )
                view = None
            else:
                embed = format_incident_embed(incident_data)
                view = IncidentActionsView(incident.id, self.bot)

            # Send notification
            message = await self.bot.send_notification(embed, view)

            if message:
                # Track the message for threading
                self.bot.track_incident_thread(incident.id, message.id)
                return True

            return False

        except Exception as e:
            logger.error(
                "Failed to send Discord notification",
                incident_id=incident.id,
                error=str(e),
            )
            return False

    async def send_analysis_notification(
        self,
        incident: "Incident",
        analysis: dict[str, Any],
    ) -> bool:
        """Send AI analysis notification for an incident.

        Args:
            incident: Related incident
            analysis: AI analysis results

        Returns:
            True if notification was sent successfully
        """
        if not self._running or not self.bot:
            return False

        try:
            incident_data = self._incident_to_dict(incident)
            incident_data["analysis"] = analysis

            embed = format_incident_embed(incident_data, analysis)

            # Try to reply to the original incident message
            thread_id = self.bot.get_incident_thread(incident.id)
            # For now, send as new message
            await self.bot.send_notification(embed)

            return True

        except Exception as e:
            logger.error(
                "Failed to send analysis notification",
                incident_id=incident.id,
                error=str(e),
            )
            return False

    async def send_remediation_notification(
        self,
        incident: "Incident",
        action: str,
        success: bool,
        message: str,
    ) -> bool:
        """Send remediation execution notification.

        Args:
            incident: Related incident
            action: Remediation action taken
            success: Whether remediation succeeded
            message: Result message

        Returns:
            True if notification was sent successfully
        """
        if not self._running or not self.bot:
            return False

        try:
            if success:
                embed = format_notification_embed(
                    title=f"\U0001F527 Remediation Executed: {action}",
                    description=message,
                    severity="success",
                    fields={
                        "Incident": incident.id,
                        "Action": action,
                        "Status": "Success",
                    },
                )
            else:
                embed = format_notification_embed(
                    title=f"\u274C Remediation Failed: {action}",
                    description=message,
                    severity="high",
                    fields={
                        "Incident": incident.id,
                        "Action": action,
                        "Status": "Failed",
                    },
                )

            await self.bot.send_notification(embed)
            return True

        except Exception as e:
            logger.error(
                "Failed to send remediation notification",
                incident_id=incident.id,
                error=str(e),
            )
            return False

    def _incident_to_dict(self, incident: "Incident") -> dict[str, Any]:
        """Convert an Incident model to a dictionary for formatters.

        Args:
            incident: Incident model

        Returns:
            Dictionary representation
        """
        # Get primary service
        service = "unknown"
        if incident.affected_services:
            service = list(incident.affected_services)[0]

        # Get primary namespace
        namespace = None
        if incident.affected_namespaces:
            namespace = list(incident.affected_namespaces)[0]

        # Determine severity from priority
        severity_map = {
            "P1": "critical",
            "P2": "high",
            "P3": "medium",
            "P4": "low",
        }
        severity = severity_map.get(incident.priority.value, "medium")

        return {
            "id": incident.id,
            "title": incident.title,
            "description": incident.description,
            "severity": severity,
            "status": incident.status.value,
            "service": service,
            "namespace": namespace,
            "alert_count": len(incident.alerts),
            "created_at": incident.created_at.isoformat(),
            "affected_services": list(incident.affected_services),
        }

    def _format_duration(self, seconds: float) -> str:
        """Format duration in seconds to human-readable string.

        Args:
            seconds: Duration in seconds

        Returns:
            Human-readable duration
        """
        if seconds < 60:
            return f"{seconds:.0f}s"
        elif seconds < 3600:
            return f"{seconds / 60:.0f}m"
        else:
            hours = seconds / 3600
            return f"{hours:.1f}h"

    async def health_check(self) -> tuple[bool, str]:
        """Check Discord integration health.

        Returns:
            Tuple of (healthy, message)
        """
        if not self.enabled:
            return True, "Discord integration disabled"

        if not self._running:
            return False, "Discord bot not running"

        if not self.bot:
            return False, "Discord bot not initialized"

        if not self.bot.is_ready():
            return False, "Discord bot not ready"

        return True, f"Connected as {self.bot.user}"

    @property
    def is_running(self) -> bool:
        """Check if the Discord bot is running."""
        return self._running and self.bot is not None and self.bot.is_ready()


# Global instance for easy access
_discord_integration: DiscordIntegration | None = None


def get_discord_integration() -> DiscordIntegration | None:
    """Get the global Discord integration instance.

    Returns:
        DiscordIntegration instance or None
    """
    return _discord_integration


async def start_discord_integration(settings: "Settings") -> DiscordIntegration:
    """Start Discord integration with given settings.

    Args:
        settings: Application settings

    Returns:
        Started DiscordIntegration instance
    """
    global _discord_integration

    _discord_integration = DiscordIntegration(settings)
    await _discord_integration.start()

    return _discord_integration


async def stop_discord_integration() -> None:
    """Stop the global Discord integration."""
    global _discord_integration

    if _discord_integration:
        await _discord_integration.stop()
        _discord_integration = None
