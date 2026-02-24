"""Microsoft Teams Bot Framework bot implementation for KubeAI-Ops.

This module implements the core bot logic using the Bot Framework SDK,
handling messages, commands, and Adaptive Card interactions.
"""

from typing import Any, Optional, Protocol
import re

import structlog
from botbuilder.core import ActivityHandler, TurnContext, CardFactory
from botbuilder.schema import (
    Activity,
    ActivityTypes,
    ChannelAccount,
    Mention,
    InvokeResponse,
)

from .cards import (
    build_incident_card,
    build_status_card,
    build_diagnosis_card,
    build_help_card,
    build_incidents_list_card,
)
from .actions import handle_card_action
from .commands import CommandHandler
from .formatters import format_error_message

logger = structlog.get_logger(__name__)


class AIEngineProtocol(Protocol):
    """Protocol for AI engine interface."""

    async def analyze_service(self, service: str, context: dict[str, Any]) -> Any:
        """Analyze a service and return diagnosis."""
        ...


class IncidentServiceProtocol(Protocol):
    """Protocol for incident service interface."""

    async def get_incident(self, incident_id: str) -> Any:
        """Get incident by ID."""
        ...

    async def list_incidents(
        self, status: Optional[str] = None, limit: int = 10
    ) -> list[Any]:
        """List incidents with optional filters."""
        ...

    async def acknowledge(self, incident_id: str, user: str) -> Any:
        """Acknowledge an incident."""
        ...

    async def escalate(self, incident_id: str, user: str) -> Any:
        """Escalate an incident."""
        ...


class RemediationServiceProtocol(Protocol):
    """Protocol for remediation service interface."""

    async def restart_pod(self, incident_id: str) -> Any:
        """Restart a pod for an incident."""
        ...

    async def scale_deployment(
        self, incident_id: str, replicas: int
    ) -> Any:
        """Scale a deployment."""
        ...


class ClusterServiceProtocol(Protocol):
    """Protocol for cluster service interface."""

    async def get_status(self) -> Any:
        """Get cluster status."""
        ...


class TeamsSettings:
    """Settings for Teams bot configuration."""

    def __init__(
        self,
        app_id: str,
        app_password: str,
        notification_channel_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ):
        self.teams_app_id = app_id
        self.teams_app_password = app_password
        self.teams_notification_channel_id = notification_channel_id
        self.teams_tenant_id = tenant_id


class KubeAITeamsBot(ActivityHandler):
    """Microsoft Teams bot for KubeAI-Ops incident management.

    Handles incoming messages, commands, and Adaptive Card actions.
    Provides interactive incident management through Teams.
    """

    def __init__(
        self,
        settings: TeamsSettings,
        ai_engine: Optional[AIEngineProtocol] = None,
        incident_service: Optional[IncidentServiceProtocol] = None,
        remediation_service: Optional[RemediationServiceProtocol] = None,
        cluster_service: Optional[ClusterServiceProtocol] = None,
    ):
        """Initialize the Teams bot.

        Args:
            settings: Teams bot settings including app ID and password
            ai_engine: Optional AI engine for analysis
            incident_service: Optional incident management service
            remediation_service: Optional remediation execution service
            cluster_service: Optional cluster status service
        """
        super().__init__()
        self.settings = settings
        self.ai_engine = ai_engine
        self.incident_service = incident_service
        self.remediation_service = remediation_service
        self.cluster_service = cluster_service
        self.logger = logger.bind(component="teams_bot")

        # Initialize command handler
        self.command_handler = CommandHandler(
            ai_engine=ai_engine,
            incident_service=incident_service,
            cluster_service=cluster_service,
        )

    async def on_turn(self, turn_context: TurnContext) -> None:
        """Handle incoming turn.

        Args:
            turn_context: Context for the current turn of conversation
        """
        await super().on_turn(turn_context)

    async def on_message_activity(self, turn_context: TurnContext) -> None:
        """Handle incoming message activity.

        Parses commands from messages and routes to appropriate handlers.

        Args:
            turn_context: Context for the current turn of conversation
        """
        try:
            text = turn_context.activity.text or ""
            text = text.strip()

            # Remove bot mention from the text
            text = self._remove_mention(text, turn_context)
            text = text.lower().strip()

            self.logger.info(
                "Received message",
                text=text,
                user=turn_context.activity.from_property.name,
                channel=turn_context.activity.channel_id,
            )

            # Parse and route command
            if text.startswith("status"):
                await self._handle_status(turn_context, text)
            elif text.startswith("incidents"):
                await self._handle_incidents(turn_context, text)
            elif text.startswith("diagnose"):
                await self._handle_diagnose(turn_context, text)
            elif text.startswith("help") or text == "?":
                await self._handle_help(turn_context)
            elif text.startswith("ack") or text.startswith("acknowledge"):
                await self._handle_acknowledge(turn_context, text)
            elif text.startswith("escalate"):
                await self._handle_escalate(turn_context, text)
            else:
                await self._handle_unknown(turn_context)

        except Exception as e:
            self.logger.error("Error handling message", error=str(e), exc_info=True)
            await self._send_error(turn_context, f"An error occurred: {str(e)}")

    async def on_invoke_activity(self, turn_context: TurnContext) -> InvokeResponse:
        """Handle Adaptive Card Action.Execute invocations.

        Args:
            turn_context: Context for the current turn of conversation

        Returns:
            InvokeResponse with the result
        """
        try:
            activity = turn_context.activity

            if activity.name == "adaptiveCard/action":
                return await self._handle_card_action(turn_context)
            else:
                self.logger.warning("Unknown invoke activity", name=activity.name)
                return InvokeResponse(status=200)

        except Exception as e:
            self.logger.error("Error handling invoke", error=str(e), exc_info=True)
            return InvokeResponse(
                status=500,
                body={"error": str(e)},
            )

    async def on_members_added_activity(
        self, members_added: list[ChannelAccount], turn_context: TurnContext
    ) -> None:
        """Handle new members added to the conversation.

        Sends a welcome message when the bot is added to a channel or conversation.

        Args:
            members_added: List of new members
            turn_context: Context for the current turn of conversation
        """
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                welcome_card = build_help_card()
                await turn_context.send_activity(
                    Activity(
                        type=ActivityTypes.message,
                        attachments=[CardFactory.adaptive_card(welcome_card)],
                    )
                )
                self.logger.info(
                    "Sent welcome message",
                    member_id=member.id,
                    member_name=member.name,
                )

    def _remove_mention(self, text: str, turn_context: TurnContext) -> str:
        """Remove bot mention from message text.

        Args:
            text: Original message text
            turn_context: Context for the current turn

        Returns:
            Text with bot mention removed
        """
        if not turn_context.activity.entities:
            return text

        for entity in turn_context.activity.entities:
            if entity.type == "mention":
                # Get the mentioned text and remove it
                mention_text = entity.additional_properties.get("text", "")
                if mention_text:
                    text = text.replace(mention_text, "").strip()

        return text

    async def _handle_status(self, turn_context: TurnContext, text: str) -> None:
        """Handle status command.

        Args:
            turn_context: Context for the current turn
            text: Command text
        """
        try:
            status = await self.command_handler.handle_status()
            card = build_status_card(status)
            await turn_context.send_activity(
                Activity(
                    type=ActivityTypes.message,
                    attachments=[CardFactory.adaptive_card(card)],
                )
            )
        except Exception as e:
            self.logger.error("Status command failed", error=str(e))
            await self._send_error(turn_context, f"Failed to get status: {str(e)}")

    async def _handle_incidents(self, turn_context: TurnContext, text: str) -> None:
        """Handle incidents command.

        Args:
            turn_context: Context for the current turn
            text: Command text
        """
        try:
            # Parse optional filters
            parts = text.split()
            status_filter = None
            limit = 10

            for i, part in enumerate(parts):
                if part == "--status" and i + 1 < len(parts):
                    status_filter = parts[i + 1]
                elif part == "--limit" and i + 1 < len(parts):
                    try:
                        limit = int(parts[i + 1])
                    except ValueError:
                        pass

            incidents = await self.command_handler.handle_incidents(
                status=status_filter, limit=limit
            )
            card = build_incidents_list_card(incidents)
            await turn_context.send_activity(
                Activity(
                    type=ActivityTypes.message,
                    attachments=[CardFactory.adaptive_card(card)],
                )
            )
        except Exception as e:
            self.logger.error("Incidents command failed", error=str(e))
            await self._send_error(turn_context, f"Failed to list incidents: {str(e)}")

    async def _handle_diagnose(self, turn_context: TurnContext, text: str) -> None:
        """Handle diagnose command.

        Args:
            turn_context: Context for the current turn
            text: Command text
        """
        try:
            # Parse service name
            parts = text.split()
            if len(parts) < 2:
                await self._send_error(
                    turn_context, "Usage: diagnose <service-name>"
                )
                return

            service = parts[1]
            analysis = await self.command_handler.handle_diagnose(service)
            card = build_diagnosis_card(service, analysis)
            await turn_context.send_activity(
                Activity(
                    type=ActivityTypes.message,
                    attachments=[CardFactory.adaptive_card(card)],
                )
            )
        except Exception as e:
            self.logger.error("Diagnose command failed", error=str(e))
            await self._send_error(turn_context, f"Failed to diagnose: {str(e)}")

    async def _handle_acknowledge(self, turn_context: TurnContext, text: str) -> None:
        """Handle acknowledge command.

        Args:
            turn_context: Context for the current turn
            text: Command text
        """
        try:
            parts = text.split()
            if len(parts) < 2:
                await self._send_error(
                    turn_context, "Usage: acknowledge <incident-id>"
                )
                return

            incident_id = parts[1]
            user = turn_context.activity.from_property.name or "unknown"

            if self.incident_service:
                await self.incident_service.acknowledge(incident_id, user)
                await turn_context.send_activity(
                    f"Incident {incident_id} acknowledged by {user}"
                )
            else:
                await self._send_error(turn_context, "Incident service not available")
        except Exception as e:
            self.logger.error("Acknowledge command failed", error=str(e))
            await self._send_error(turn_context, f"Failed to acknowledge: {str(e)}")

    async def _handle_escalate(self, turn_context: TurnContext, text: str) -> None:
        """Handle escalate command.

        Args:
            turn_context: Context for the current turn
            text: Command text
        """
        try:
            parts = text.split()
            if len(parts) < 2:
                await self._send_error(
                    turn_context, "Usage: escalate <incident-id>"
                )
                return

            incident_id = parts[1]
            user = turn_context.activity.from_property.name or "unknown"

            if self.incident_service:
                await self.incident_service.escalate(incident_id, user)
                await turn_context.send_activity(
                    f"Incident {incident_id} escalated by {user}"
                )
            else:
                await self._send_error(turn_context, "Incident service not available")
        except Exception as e:
            self.logger.error("Escalate command failed", error=str(e))
            await self._send_error(turn_context, f"Failed to escalate: {str(e)}")

    async def _handle_help(self, turn_context: TurnContext) -> None:
        """Handle help command.

        Args:
            turn_context: Context for the current turn
        """
        card = build_help_card()
        await turn_context.send_activity(
            Activity(
                type=ActivityTypes.message,
                attachments=[CardFactory.adaptive_card(card)],
            )
        )

    async def _handle_unknown(self, turn_context: TurnContext) -> None:
        """Handle unknown command.

        Args:
            turn_context: Context for the current turn
        """
        await turn_context.send_activity(
            "I didn't understand that command. Type 'help' to see available commands."
        )

    async def _handle_card_action(self, turn_context: TurnContext) -> InvokeResponse:
        """Handle Adaptive Card action.

        Args:
            turn_context: Context for the current turn

        Returns:
            InvokeResponse with the result
        """
        return await handle_card_action(
            turn_context=turn_context,
            incident_service=self.incident_service,
            remediation_service=self.remediation_service,
            cluster_service=self.cluster_service,
        )

    async def _send_error(self, turn_context: TurnContext, message: str) -> None:
        """Send an error message.

        Args:
            turn_context: Context for the current turn
            message: Error message
        """
        error_text = format_error_message(message)
        await turn_context.send_activity(error_text)


def create_teams_bot(
    settings: TeamsSettings,
    ai_engine: Optional[AIEngineProtocol] = None,
    incident_service: Optional[IncidentServiceProtocol] = None,
    remediation_service: Optional[RemediationServiceProtocol] = None,
    cluster_service: Optional[ClusterServiceProtocol] = None,
) -> KubeAITeamsBot:
    """Factory function to create a Teams bot instance.

    Args:
        settings: Teams bot settings
        ai_engine: Optional AI engine for analysis
        incident_service: Optional incident management service
        remediation_service: Optional remediation execution service
        cluster_service: Optional cluster status service

    Returns:
        Configured KubeAITeamsBot instance
    """
    return KubeAITeamsBot(
        settings=settings,
        ai_engine=ai_engine,
        incident_service=incident_service,
        remediation_service=remediation_service,
        cluster_service=cluster_service,
    )
