"""Teams integration with FastAPI and proactive messaging support.

This module provides the integration layer between the Teams bot and
FastAPI/aiohttp, as well as proactive messaging capabilities.
"""

from typing import Any, Optional, Protocol
import json

import structlog
from aiohttp import web
from botbuilder.core import BotFrameworkAdapter, BotFrameworkAdapterSettings
from botbuilder.schema import Activity, ActivityTypes, ConversationReference

from ..base import (
    ChatOpsProvider,
    ChatOpsResult,
    CommandContext,
    IncidentNotification,
    AnalysisResult,
    RemediationResult,
)
from .bot import KubeAITeamsBot, TeamsSettings
from .cards import (
    build_incident_card,
    build_diagnosis_card,
    build_remediation_card,
    build_status_card,
    Incident,
    Analysis,
    ClusterStatus,
    ServiceStatus,
)
from .formatters import (
    format_incident_notification,
    format_remediation_result,
    format_diagnosis_message,
)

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


class ClusterServiceProtocol(Protocol):
    """Protocol for cluster service interface."""

    async def get_status(self) -> Any:
        """Get cluster status."""
        ...


class TeamsIntegration:
    """Integration layer for Microsoft Teams Bot Framework.

    Handles incoming webhook requests from Teams and provides
    proactive messaging capabilities.
    """

    def __init__(
        self,
        settings: TeamsSettings,
        bot: KubeAITeamsBot,
    ):
        """Initialize the Teams integration.

        Args:
            settings: Teams bot settings
            bot: KubeAITeamsBot instance
        """
        self.settings = settings
        self.bot = bot
        self.logger = logger.bind(component="teams_integration")

        # Initialize Bot Framework adapter
        adapter_settings = BotFrameworkAdapterSettings(
            app_id=settings.teams_app_id,
            app_password=settings.teams_app_password,
        )
        self.adapter = BotFrameworkAdapter(adapter_settings)
        self.adapter.on_turn_error = self._on_error

        # Store conversation references for proactive messaging
        self._conversation_references: dict[str, ConversationReference] = {}

    async def _on_error(self, context, error: Exception) -> None:
        """Handle errors during bot processing.

        Args:
            context: Turn context
            error: The exception that occurred
        """
        self.logger.error(
            "Bot error",
            error=str(error),
            exc_info=True,
        )
        await context.send_activity("An error occurred while processing your request.")

    async def messages(self, request: web.Request) -> web.Response:
        """Handle incoming Teams messages.

        This is the webhook endpoint that Teams calls for all messages.

        Args:
            request: aiohttp Request

        Returns:
            aiohttp Response
        """
        try:
            body = await request.json()
            activity = Activity().deserialize(body)
            auth_header = request.headers.get("Authorization", "")

            self.logger.info(
                "Received Teams message",
                activity_type=activity.type,
                channel_id=activity.channel_id,
            )

            # Store conversation reference for proactive messaging
            self._store_conversation_reference(activity)

            # Process the activity
            response = await self.adapter.process_activity(
                activity, auth_header, self.bot.on_turn
            )

            if response:
                return web.json_response(
                    response.body if response.body else {},
                    status=response.status,
                )
            return web.Response(status=201)

        except json.JSONDecodeError as e:
            self.logger.error("Invalid JSON in request", error=str(e))
            return web.Response(status=400, text="Invalid JSON")
        except Exception as e:
            self.logger.error("Error processing message", error=str(e), exc_info=True)
            return web.Response(status=500, text=str(e))

    def _store_conversation_reference(self, activity: Activity) -> None:
        """Store conversation reference for proactive messaging.

        Args:
            activity: Incoming activity
        """
        if activity.conversation:
            conversation_id = activity.conversation.id
            reference = ConversationReference(
                activity_id=activity.id,
                user=activity.from_property,
                bot=activity.recipient,
                conversation=activity.conversation,
                channel_id=activity.channel_id,
                service_url=activity.service_url,
            )
            self._conversation_references[conversation_id] = reference
            self.logger.debug(
                "Stored conversation reference",
                conversation_id=conversation_id,
            )

    async def send_notification(
        self,
        channel_id: str,
        card: dict,
    ) -> ChatOpsResult:
        """Send proactive notification to Teams channel.

        Args:
            channel_id: Teams channel ID
            card: Adaptive Card dictionary

        Returns:
            ChatOpsResult with status
        """
        try:
            reference = self._conversation_references.get(channel_id)
            if not reference:
                # Try using the default notification channel
                if self.settings.teams_notification_channel_id:
                    reference = self._conversation_references.get(
                        self.settings.teams_notification_channel_id
                    )

            if not reference:
                return ChatOpsResult.fail(
                    "No conversation reference found for channel",
                    error=f"Channel {channel_id} not registered",
                )

            async def send_card(turn_context):
                from botbuilder.core import CardFactory

                activity = Activity(
                    type=ActivityTypes.message,
                    attachments=[CardFactory.adaptive_card(card)],
                )
                await turn_context.send_activity(activity)

            await self.adapter.continue_conversation(
                reference,
                send_card,
                self.settings.teams_app_id,
            )

            self.logger.info(
                "Sent proactive notification",
                channel_id=channel_id,
            )
            return ChatOpsResult.ok("Notification sent successfully")

        except Exception as e:
            self.logger.error(
                "Failed to send notification",
                channel_id=channel_id,
                error=str(e),
                exc_info=True,
            )
            return ChatOpsResult.fail(
                f"Failed to send notification: {str(e)}",
                error=str(e),
            )

    async def send_message(
        self,
        channel_id: str,
        message: str,
    ) -> ChatOpsResult:
        """Send a text message to Teams channel.

        Args:
            channel_id: Teams channel ID
            message: Text message

        Returns:
            ChatOpsResult with status
        """
        try:
            reference = self._conversation_references.get(channel_id)
            if not reference:
                if self.settings.teams_notification_channel_id:
                    reference = self._conversation_references.get(
                        self.settings.teams_notification_channel_id
                    )

            if not reference:
                return ChatOpsResult.fail(
                    "No conversation reference found for channel",
                    error=f"Channel {channel_id} not registered",
                )

            async def send_text(turn_context):
                await turn_context.send_activity(message)

            await self.adapter.continue_conversation(
                reference,
                send_text,
                self.settings.teams_app_id,
            )

            self.logger.info(
                "Sent message",
                channel_id=channel_id,
            )
            return ChatOpsResult.ok("Message sent successfully")

        except Exception as e:
            self.logger.error(
                "Failed to send message",
                channel_id=channel_id,
                error=str(e),
            )
            return ChatOpsResult.fail(
                f"Failed to send message: {str(e)}",
                error=str(e),
            )

    def get_registered_channels(self) -> list[str]:
        """Get list of registered channel IDs.

        Returns:
            List of channel IDs
        """
        return list(self._conversation_references.keys())


class TeamsChatOps(ChatOpsProvider):
    """ChatOps provider for Microsoft Teams.

    Implements the ChatOpsProvider interface for Teams integration,
    providing incident notifications and command handling.
    """

    provider_name = "teams"

    def __init__(
        self,
        config: dict[str, Any],
        ai_engine: Optional[AIEngineProtocol] = None,
        incident_service: Optional[IncidentServiceProtocol] = None,
        remediation_service: Optional[RemediationServiceProtocol] = None,
        cluster_service: Optional[ClusterServiceProtocol] = None,
    ):
        """Initialize the Teams ChatOps provider.

        Args:
            config: Configuration dictionary with Teams settings
            ai_engine: Optional AI engine for analysis
            incident_service: Optional incident management service
            remediation_service: Optional remediation execution service
            cluster_service: Optional cluster status service
        """
        super().__init__(config)

        # Extract settings from config
        self.settings = TeamsSettings(
            app_id=config.get("teams_app_id", ""),
            app_password=config.get("teams_app_password", ""),
            notification_channel_id=config.get("teams_notification_channel_id"),
            tenant_id=config.get("teams_tenant_id"),
        )

        # Create bot instance
        self.bot = KubeAITeamsBot(
            settings=self.settings,
            ai_engine=ai_engine,
            incident_service=incident_service,
            remediation_service=remediation_service,
            cluster_service=cluster_service,
        )

        # Create integration
        self.integration = TeamsIntegration(
            settings=self.settings,
            bot=self.bot,
        )

        self._initialized = False

    async def initialize(self) -> ChatOpsResult:
        """Initialize the Teams provider.

        Returns:
            Result indicating success or failure
        """
        try:
            # Validate settings
            if not self.settings.teams_app_id:
                return ChatOpsResult.fail(
                    "Teams App ID not configured",
                    error="Missing TEAMS_APP_ID",
                )
            if not self.settings.teams_app_password:
                return ChatOpsResult.fail(
                    "Teams App Password not configured",
                    error="Missing TEAMS_APP_PASSWORD",
                )

            self._initialized = True
            self.logger.info("Teams provider initialized")
            return ChatOpsResult.ok("Teams provider initialized successfully")

        except Exception as e:
            self.logger.error("Failed to initialize Teams provider", error=str(e))
            return ChatOpsResult.fail(
                f"Initialization failed: {str(e)}",
                error=str(e),
            )

    async def shutdown(self) -> None:
        """Shutdown the Teams provider."""
        self._initialized = False
        self.logger.info("Teams provider shutdown")

    async def send_incident_notification(
        self,
        incident: IncidentNotification,
        channel: Optional[str] = None,
        thread_ts: Optional[str] = None,
    ) -> ChatOpsResult:
        """Send an incident notification.

        Args:
            incident: Incident data to notify about
            channel: Optional channel override
            thread_ts: Optional thread timestamp (not used in Teams)

        Returns:
            Result with message ID
        """
        try:
            # Convert to internal Incident type
            internal_incident = Incident(
                id=incident.id,
                title=incident.title,
                severity=incident.severity,
                status=incident.status,
                service=incident.service or "",
                namespace=incident.namespace or "",
                description=incident.description,
                alert_count=incident.alert_count,
                labels=incident.labels,
            )

            # Build Adaptive Card
            card = build_incident_card(internal_incident)

            # Determine channel
            target_channel = channel or self.settings.teams_notification_channel_id
            if not target_channel:
                return ChatOpsResult.fail(
                    "No target channel specified",
                    error="Missing channel ID",
                )

            # Send notification
            return await self.integration.send_notification(target_channel, card)

        except Exception as e:
            self.logger.error(
                "Failed to send incident notification",
                incident_id=incident.id,
                error=str(e),
            )
            return ChatOpsResult.fail(
                f"Failed to send notification: {str(e)}",
                error=str(e),
            )

    async def send_analysis_result(
        self,
        incident: IncidentNotification,
        analysis: AnalysisResult,
        channel: Optional[str] = None,
        thread_ts: Optional[str] = None,
    ) -> ChatOpsResult:
        """Send AI analysis results.

        Args:
            incident: Related incident
            analysis: AI analysis result
            channel: Optional channel override
            thread_ts: Optional thread timestamp (not used in Teams)

        Returns:
            Result of the operation
        """
        try:
            # Convert to internal types
            internal_incident = Incident(
                id=incident.id,
                title=incident.title,
                severity=incident.severity,
                status=incident.status,
                service=incident.service or "",
                namespace=incident.namespace or "",
                description=incident.description,
                alert_count=incident.alert_count,
                labels=incident.labels,
            )

            internal_analysis = Analysis(
                summary=analysis.summary,
                root_cause=analysis.root_cause,
                recommendation=analysis.recommendation,
                confidence=analysis.confidence,
                evidence=analysis.evidence,
            )

            # Build card with analysis
            card = build_incident_card(internal_incident, internal_analysis)

            # Determine channel
            target_channel = channel or self.settings.teams_notification_channel_id
            if not target_channel:
                return ChatOpsResult.fail(
                    "No target channel specified",
                    error="Missing channel ID",
                )

            return await self.integration.send_notification(target_channel, card)

        except Exception as e:
            self.logger.error(
                "Failed to send analysis result",
                incident_id=incident.id,
                error=str(e),
            )
            return ChatOpsResult.fail(
                f"Failed to send analysis: {str(e)}",
                error=str(e),
            )

    async def send_remediation_result(
        self,
        incident: IncidentNotification,
        result: RemediationResult,
        channel: Optional[str] = None,
        thread_ts: Optional[str] = None,
    ) -> ChatOpsResult:
        """Send remediation execution results.

        Args:
            incident: Related incident
            result: Remediation result
            channel: Optional channel override
            thread_ts: Optional thread timestamp (not used in Teams)

        Returns:
            Result of the operation
        """
        try:
            # Build remediation card
            card = build_remediation_card(
                incident_id=incident.id,
                action=result.action,
                success=result.success,
                message=result.message,
                details=result.details,
            )

            # Determine channel
            target_channel = channel or self.settings.teams_notification_channel_id
            if not target_channel:
                return ChatOpsResult.fail(
                    "No target channel specified",
                    error="Missing channel ID",
                )

            return await self.integration.send_notification(target_channel, card)

        except Exception as e:
            self.logger.error(
                "Failed to send remediation result",
                incident_id=incident.id,
                error=str(e),
            )
            return ChatOpsResult.fail(
                f"Failed to send remediation result: {str(e)}",
                error=str(e),
            )

    async def handle_command(
        self,
        command: str,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle a command.

        Note: In Teams, commands are handled through the bot's message activity
        handler, not through this method. This is provided for interface compatibility.

        Args:
            command: Command name
            args: Command arguments
            context: Command execution context

        Returns:
            Result of command execution
        """
        self.logger.warning(
            "Direct command handling not supported in Teams",
            command=command,
            args=args,
        )
        return ChatOpsResult.fail(
            "Commands are handled through Teams bot messages",
            error="Use Teams chat to send commands",
        )

    async def update_message(
        self,
        channel: str,
        message_ts: str,
        content: dict[str, Any],
    ) -> ChatOpsResult:
        """Update an existing message.

        Note: Teams message updates work differently through Adaptive Card refresh.

        Args:
            channel: Channel ID
            message_ts: Message timestamp
            content: New message content

        Returns:
            Result of the update
        """
        self.logger.warning(
            "Direct message updates not fully supported in Teams",
            channel=channel,
            message_ts=message_ts,
        )
        return ChatOpsResult.fail(
            "Message updates use Adaptive Card refresh in Teams",
            error="Use card actions for updates",
        )

    async def health_check(self) -> tuple[bool, str]:
        """Check provider health.

        Returns:
            Tuple of (healthy, message)
        """
        if not self._initialized:
            return False, "Provider not initialized"

        if not self.settings.teams_app_id:
            return False, "App ID not configured"

        if not self.settings.teams_app_password:
            return False, "App password not configured"

        return True, "Teams provider healthy"

    def get_aiohttp_app(self) -> web.Application:
        """Get aiohttp application for webhook handling.

        Returns:
            aiohttp Application with routes configured
        """
        app = web.Application()
        app.router.add_post("/api/messages", self.integration.messages)
        return app


def create_teams_chatops(
    config: dict[str, Any],
    ai_engine: Optional[AIEngineProtocol] = None,
    incident_service: Optional[IncidentServiceProtocol] = None,
    remediation_service: Optional[RemediationServiceProtocol] = None,
    cluster_service: Optional[ClusterServiceProtocol] = None,
) -> TeamsChatOps:
    """Factory function to create a TeamsChatOps instance.

    Args:
        config: Configuration dictionary
        ai_engine: Optional AI engine
        incident_service: Optional incident service
        remediation_service: Optional remediation service
        cluster_service: Optional cluster service

    Returns:
        Configured TeamsChatOps instance
    """
    return TeamsChatOps(
        config=config,
        ai_engine=ai_engine,
        incident_service=incident_service,
        remediation_service=remediation_service,
        cluster_service=cluster_service,
    )
