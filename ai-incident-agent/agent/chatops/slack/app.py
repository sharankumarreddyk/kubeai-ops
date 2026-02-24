"""Slack Bolt async app integration for KubeAI-Ops ChatOps."""

from typing import Any, TYPE_CHECKING

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..base import (
    AnalysisResult,
    ChatOpsProvider,
    ChatOpsResult,
    CommandContext,
    IncidentNotification,
    RemediationResult,
)
from .commands import SlackCommandHandler
from .events import SlackEventHandler, SlackEventRouter
from .formatters import (
    format_diagnosis_result,
    format_incident_notification,
    format_remediation_result,
)
from .interactions import SlackInteractionHandler

if TYPE_CHECKING:
    from ...alert_ingester import AlertIngester
    from ...config import Settings

logger = structlog.get_logger(__name__)


class SlackChatOps(ChatOpsProvider):
    """Slack ChatOps provider using Slack Bolt for async handling."""

    provider_name = "slack"

    def __init__(
        self,
        bot_token: str,
        signing_secret: str,
        app_token: str | None = None,
        default_channel: str = "#incidents",
        alert_ingester: "AlertIngester | None" = None,
        ai_engine: Any = None,
        remediation_executor: Any = None,
        log_correlator: Any = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        """Initialize Slack ChatOps.

        Args:
            bot_token: Slack Bot OAuth token (xoxb-...)
            signing_secret: Slack request signing secret
            app_token: Slack App-level token for Socket Mode (xapp-...)
            default_channel: Default channel for notifications
            alert_ingester: Alert ingester for incident data
            ai_engine: AI engine for diagnosis
            remediation_executor: Remediation executor
            log_correlator: Log correlator
            config: Additional configuration
        """
        super().__init__(config)

        self.bot_token = bot_token
        self.signing_secret = signing_secret
        self.app_token = app_token
        self.default_channel = default_channel

        # Service dependencies
        self.alert_ingester = alert_ingester
        self.ai_engine = ai_engine
        self.remediation_executor = remediation_executor
        self.log_correlator = log_correlator

        # Slack Bolt app (initialized lazily)
        self._app = None
        self._handler = None
        self._client = None
        self._bot_user_id: str | None = None

        # Handlers
        self.command_handler = SlackCommandHandler(
            alert_ingester=alert_ingester,
            ai_engine=ai_engine,
        )
        self.interaction_handler = SlackInteractionHandler(
            alert_ingester=alert_ingester,
            remediation_executor=remediation_executor,
            log_correlator=log_correlator,
        )

        # FastAPI router for webhook endpoints
        self.router = APIRouter(prefix="/slack", tags=["slack"])
        self._setup_routes()

        # Track message timestamps for thread replies
        self._message_timestamps: dict[str, str] = {}

    def _setup_routes(self) -> None:
        """Set up FastAPI routes for Slack webhooks."""

        @self.router.post("/events")
        async def slack_events(request: Request) -> JSONResponse:
            """Handle Slack Events API requests."""
            return await self._handle_events_request(request)

        @self.router.post("/commands")
        async def slack_commands(request: Request) -> JSONResponse:
            """Handle Slack slash commands."""
            return await self._handle_command_request(request)

        @self.router.post("/interactions")
        async def slack_interactions(request: Request) -> JSONResponse:
            """Handle Slack interactive components."""
            return await self._handle_interaction_request(request)

    async def initialize(self) -> ChatOpsResult:
        """Initialize the Slack app and verify connection.

        Returns:
            Result indicating success or failure
        """
        try:
            from slack_bolt.async_app import AsyncApp
            from slack_bolt.adapter.fastapi.async_handler import AsyncSlackRequestHandler

            # Initialize Bolt app
            self._app = AsyncApp(
                token=self.bot_token,
                signing_secret=self.signing_secret,
            )

            # Create request handler
            self._handler = AsyncSlackRequestHandler(self._app)

            # Get client for API calls
            self._client = self._app.client

            # Verify authentication and get bot user ID
            auth_response = await self._client.auth_test()
            if not auth_response.get("ok"):
                return ChatOpsResult.fail(
                    "Slack authentication failed",
                    error=auth_response.get("error", "Unknown error"),
                )

            self._bot_user_id = auth_response.get("user_id")

            # Register event handlers
            self._register_handlers()

            self.logger.info(
                "Slack ChatOps initialized",
                bot_user_id=self._bot_user_id,
                team=auth_response.get("team"),
            )

            return ChatOpsResult.ok(
                f"Slack connected as {auth_response.get('user')}",
                data={
                    "bot_user_id": self._bot_user_id,
                    "team": auth_response.get("team"),
                    "team_id": auth_response.get("team_id"),
                },
            )

        except ImportError as e:
            self.logger.error("slack-bolt not installed", error=str(e))
            return ChatOpsResult.fail(
                "slack-bolt package not installed",
                error="Install slack-bolt: pip install slack-bolt",
            )
        except Exception as e:
            self.logger.error("Slack initialization failed", error=str(e))
            return ChatOpsResult.fail(
                f"Slack initialization failed: {e}",
                error=str(e),
            )

    def _register_handlers(self) -> None:
        """Register Slack Bolt event handlers."""
        if not self._app:
            return

        # Create event handler with command handler
        event_handler = SlackEventHandler(
            command_handler=self.command_handler,
            bot_user_id=self._bot_user_id,
        )

        # Register app_mention handler
        @self._app.event("app_mention")
        async def handle_app_mention(event: dict, say: Any) -> None:
            await event_handler.handle_app_mention(event, say)

        # Register message handler (for DMs)
        @self._app.event("message")
        async def handle_message(event: dict, say: Any) -> None:
            await event_handler.handle_message(event, say)

        # Register slash command handler
        @self._app.command("/kubeai")
        async def handle_kubeai_command(ack: Any, command: dict, respond: Any) -> None:
            await ack()
            await self._process_slash_command(command, respond)

        # Register action handlers
        @self._app.action(re.compile(r"^action_.*"))
        async def handle_action(ack: Any, body: dict, client: Any) -> None:
            await ack()
            await self._process_action(body, client)

        # Register modal submission handlers
        @self._app.view(re.compile(r".*_modal_submit$"))
        async def handle_modal_submit(ack: Any, body: dict, client: Any) -> None:
            await ack()
            await self._process_modal_submission(body, client)

        self.logger.info("Slack handlers registered")

    async def shutdown(self) -> None:
        """Shutdown the Slack app gracefully."""
        self.logger.info("Shutting down Slack ChatOps")
        # Clean up any resources
        self._app = None
        self._handler = None
        self._client = None

    async def send_incident_notification(
        self,
        incident: IncidentNotification,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> ChatOpsResult:
        """Send an incident notification to Slack.

        Args:
            incident: Incident data
            channel: Target channel (defaults to default_channel)
            thread_ts: Thread timestamp for threading

        Returns:
            Result with message timestamp
        """
        if not self._client:
            return ChatOpsResult.fail("Slack client not initialized")

        target_channel = channel or self.default_channel
        blocks = format_incident_notification(incident)

        try:
            response = await self._client.chat_postMessage(
                channel=target_channel,
                blocks=blocks,
                text=f"Incident: {incident.title}",  # Fallback text
                thread_ts=thread_ts,
            )

            if response.get("ok"):
                ts = response.get("ts")
                # Track message timestamp for updates
                self._message_timestamps[incident.id] = ts
                self.interaction_handler.set_thread_ts(incident.id, ts)

                self.logger.info(
                    "Incident notification sent",
                    incident_id=incident.id,
                    channel=target_channel,
                    ts=ts,
                )

                return ChatOpsResult.ok(
                    "Incident notification sent",
                    data={
                        "ts": ts,
                        "channel": response.get("channel"),
                    },
                )
            else:
                return ChatOpsResult.fail(
                    "Failed to send notification",
                    error=response.get("error"),
                )

        except Exception as e:
            self.logger.error(
                "Failed to send incident notification",
                error=str(e),
                incident_id=incident.id,
            )
            return ChatOpsResult.fail(
                f"Failed to send notification: {e}",
                error=str(e),
            )

    async def send_analysis_result(
        self,
        incident: IncidentNotification,
        analysis: AnalysisResult,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> ChatOpsResult:
        """Send AI analysis results to Slack.

        Args:
            incident: Related incident
            analysis: AI analysis result
            channel: Target channel
            thread_ts: Thread timestamp

        Returns:
            Result
        """
        if not self._client:
            return ChatOpsResult.fail("Slack client not initialized")

        target_channel = channel or self.default_channel

        # Use incident thread if available and not specified
        if not thread_ts:
            thread_ts = self._message_timestamps.get(incident.id)

        blocks = format_diagnosis_result(
            incident.service or "Unknown Service",
            analysis,
        )

        try:
            response = await self._client.chat_postMessage(
                channel=target_channel,
                blocks=blocks,
                text=f"AI Analysis for incident {incident.id}",
                thread_ts=thread_ts,
            )

            if response.get("ok"):
                self.logger.info(
                    "Analysis result sent",
                    incident_id=incident.id,
                    channel=target_channel,
                )
                return ChatOpsResult.ok(
                    "Analysis sent",
                    data={"ts": response.get("ts")},
                )
            else:
                return ChatOpsResult.fail(
                    "Failed to send analysis",
                    error=response.get("error"),
                )

        except Exception as e:
            self.logger.error(
                "Failed to send analysis",
                error=str(e),
                incident_id=incident.id,
            )
            return ChatOpsResult.fail(f"Failed to send analysis: {e}")

    async def send_remediation_result(
        self,
        incident: IncidentNotification,
        result: RemediationResult,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> ChatOpsResult:
        """Send remediation results to Slack.

        Args:
            incident: Related incident
            result: Remediation result
            channel: Target channel
            thread_ts: Thread timestamp

        Returns:
            Result
        """
        if not self._client:
            return ChatOpsResult.fail("Slack client not initialized")

        target_channel = channel or self.default_channel

        if not thread_ts:
            thread_ts = self._message_timestamps.get(incident.id)

        blocks = format_remediation_result(incident, result)

        try:
            response = await self._client.chat_postMessage(
                channel=target_channel,
                blocks=blocks,
                text=f"Remediation result for incident {incident.id}",
                thread_ts=thread_ts,
            )

            if response.get("ok"):
                self.logger.info(
                    "Remediation result sent",
                    incident_id=incident.id,
                    action=result.action,
                    success=result.success,
                )
                return ChatOpsResult.ok(
                    "Remediation result sent",
                    data={"ts": response.get("ts")},
                )
            else:
                return ChatOpsResult.fail(
                    "Failed to send remediation result",
                    error=response.get("error"),
                )

        except Exception as e:
            self.logger.error(
                "Failed to send remediation result",
                error=str(e),
            )
            return ChatOpsResult.fail(f"Failed to send result: {e}")

    async def handle_command(
        self,
        command: str,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle a slash command.

        Args:
            command: Command name
            args: Command arguments
            context: Command context

        Returns:
            Command result
        """
        return await self.command_handler.handle_command(command, args, context)

    async def update_message(
        self,
        channel: str,
        message_ts: str,
        content: dict[str, Any],
    ) -> ChatOpsResult:
        """Update an existing Slack message.

        Args:
            channel: Channel ID
            message_ts: Message timestamp
            content: New message content

        Returns:
            Update result
        """
        if not self._client:
            return ChatOpsResult.fail("Slack client not initialized")

        try:
            response = await self._client.chat_update(
                channel=channel,
                ts=message_ts,
                blocks=content.get("blocks"),
                text=content.get("text", ""),
            )

            if response.get("ok"):
                return ChatOpsResult.ok("Message updated")
            else:
                return ChatOpsResult.fail(
                    "Failed to update message",
                    error=response.get("error"),
                )

        except Exception as e:
            self.logger.error("Failed to update message", error=str(e))
            return ChatOpsResult.fail(f"Update failed: {e}")

    async def health_check(self) -> tuple[bool, str]:
        """Check Slack connection health.

        Returns:
            Tuple of (healthy, message)
        """
        if not self._client:
            return False, "Slack client not initialized"

        try:
            response = await self._client.auth_test()
            if response.get("ok"):
                return True, f"Connected as {response.get('user')}"
            else:
                return False, f"Auth test failed: {response.get('error')}"
        except Exception as e:
            return False, f"Health check failed: {e}"

    # Private methods for request handling

    async def _handle_events_request(self, request: Request) -> JSONResponse:
        """Handle incoming Slack Events API requests."""
        try:
            body = await request.json()

            # Handle URL verification challenge
            if body.get("type") == "url_verification":
                return JSONResponse({"challenge": body.get("challenge")})

            # Use Bolt handler if available
            if self._handler:
                return await self._handler.handle(request)

            return JSONResponse({"ok": True})

        except Exception as e:
            self.logger.error("Events request error", error=str(e))
            return JSONResponse({"error": str(e)}, status_code=500)

    async def _handle_command_request(self, request: Request) -> JSONResponse:
        """Handle incoming Slack slash command requests."""
        try:
            if self._handler:
                return await self._handler.handle(request)

            # Fallback handling
            form_data = await request.form()
            command_text = form_data.get("text", "")
            parts = command_text.split()
            command = parts[0] if parts else "help"
            args = parts[1:] if len(parts) > 1 else []

            context = CommandContext(
                user_id=form_data.get("user_id", ""),
                user_name=form_data.get("user_name", ""),
                channel_id=form_data.get("channel_id", ""),
                channel_name=form_data.get("channel_name"),
                command=command,
                args=args,
                raw_text=command_text,
            )

            result = await self.command_handler.handle_command(command, args, context)

            return JSONResponse({
                "response_type": "in_channel",
                "blocks": result.data.get("blocks", []),
            })

        except Exception as e:
            self.logger.error("Command request error", error=str(e))
            return JSONResponse({
                "response_type": "ephemeral",
                "text": f"Error processing command: {e}",
            })

    async def _handle_interaction_request(self, request: Request) -> JSONResponse:
        """Handle incoming Slack interactive component requests."""
        try:
            if self._handler:
                return await self._handler.handle(request)

            return JSONResponse({"ok": True})

        except Exception as e:
            self.logger.error("Interaction request error", error=str(e))
            return JSONResponse({"error": str(e)}, status_code=500)

    async def _process_slash_command(
        self,
        command: dict[str, Any],
        respond: Any,
    ) -> None:
        """Process a slash command.

        Args:
            command: Slack command data
            respond: Function to send response
        """
        command_text = command.get("text", "")
        parts = command_text.split()
        cmd = parts[0] if parts else "help"
        args = parts[1:] if len(parts) > 1 else []

        context = CommandContext(
            user_id=command.get("user_id", ""),
            user_name=command.get("user_name", ""),
            channel_id=command.get("channel_id", ""),
            channel_name=command.get("channel_name"),
            command=cmd,
            args=args,
            raw_text=command_text,
        )

        result = await self.command_handler.handle_command(cmd, args, context)

        if result.data.get("blocks"):
            await respond(
                blocks=result.data["blocks"],
                response_type="in_channel",
            )
        elif result.data.get("text"):
            await respond(
                text=result.data["text"],
                response_type="in_channel",
            )
        else:
            await respond(text=result.message)

    async def _process_action(
        self,
        body: dict[str, Any],
        client: Any,
    ) -> None:
        """Process a button action.

        Args:
            body: Slack action body
            client: Slack client
        """
        actions = body.get("actions", [])
        if not actions:
            return

        action = actions[0]
        action_id = action.get("action_id", "")
        value = action.get("value", "")
        user = body.get("user", {})
        trigger_id = body.get("trigger_id")
        response_url = body.get("response_url")
        channel = body.get("channel", {})

        result = await self.interaction_handler.handle_action(
            action_id=action_id,
            value=value,
            user_id=user.get("id", ""),
            user_name=user.get("username", ""),
            trigger_id=trigger_id,
            response_url=response_url,
        )

        # Handle modal opening
        if result.data.get("modal") and trigger_id:
            await client.views_open(
                trigger_id=trigger_id,
                view=result.data["modal"],
            )
        # Handle message response
        elif result.data.get("blocks") or result.data.get("text"):
            channel_id = channel.get("id")
            if channel_id:
                if result.data.get("blocks"):
                    await client.chat_postMessage(
                        channel=channel_id,
                        blocks=result.data["blocks"],
                    )
                else:
                    await client.chat_postMessage(
                        channel=channel_id,
                        text=result.data.get("text", result.message),
                    )

    async def _process_modal_submission(
        self,
        body: dict[str, Any],
        client: Any,
    ) -> None:
        """Process a modal submission.

        Args:
            body: Slack view submission body
            client: Slack client
        """
        view = body.get("view", {})
        callback_id = view.get("callback_id", "")
        private_metadata = view.get("private_metadata", "")
        values = view.get("state", {}).get("values", {})
        user = body.get("user", {})

        result = await self.interaction_handler.handle_modal_submission(
            callback_id=callback_id,
            private_metadata=private_metadata,
            values=values,
            user_id=user.get("id", ""),
            user_name=user.get("username", ""),
        )

        # Send response message to default channel
        if result.data.get("text"):
            await client.chat_postMessage(
                channel=self.default_channel,
                text=result.data["text"],
            )


# Need to import re for the regex patterns in handlers
import re


def create_slack_chatops(
    settings: "Settings",
    alert_ingester: "AlertIngester | None" = None,
    ai_engine: Any = None,
    remediation_executor: Any = None,
    log_correlator: Any = None,
) -> SlackChatOps | None:
    """Factory function to create SlackChatOps from settings.

    Args:
        settings: Application settings
        alert_ingester: Alert ingester
        ai_engine: AI engine
        remediation_executor: Remediation executor
        log_correlator: Log correlator

    Returns:
        SlackChatOps instance or None if not configured
    """
    if not settings.chatops_enabled:
        logger.info("ChatOps disabled in settings")
        return None

    if not settings.slack_bot_token or not settings.slack_signing_secret:
        logger.warning(
            "Slack credentials not configured",
            has_bot_token=bool(settings.slack_bot_token),
            has_signing_secret=bool(settings.slack_signing_secret),
        )
        return None

    return SlackChatOps(
        bot_token=settings.slack_bot_token,
        signing_secret=settings.slack_signing_secret,
        app_token=settings.slack_app_token,
        default_channel=settings.slack_default_channel,
        alert_ingester=alert_ingester,
        ai_engine=ai_engine,
        remediation_executor=remediation_executor,
        log_correlator=log_correlator,
    )
