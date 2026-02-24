"""Event handlers for Slack events (app_mention, message, etc.)."""

import re
from typing import Any, TYPE_CHECKING

import structlog

from ..base import ChatOpsResult, CommandContext
from .commands import SlackCommandHandler
from .formatters import format_error, format_help

if TYPE_CHECKING:
    from ...alert_ingester import AlertIngester

logger = structlog.get_logger(__name__)


class SlackEventHandler:
    """Handles Slack events like app_mention and direct messages."""

    def __init__(
        self,
        command_handler: SlackCommandHandler,
        bot_user_id: str | None = None,
    ) -> None:
        """Initialize event handler.

        Args:
            command_handler: Command handler for processing commands
            bot_user_id: Bot's user ID for mention detection
        """
        self.command_handler = command_handler
        self.bot_user_id = bot_user_id
        self.logger = logger.bind(component="slack_events")

        # Patterns for natural language processing
        self._patterns = {
            "status": re.compile(
                r"(status|health|how\s+is|what.s\s+the\s+state)",
                re.IGNORECASE,
            ),
            "incidents": re.compile(
                r"(incidents?|issues?|problems?|alerts?|what.s\s+wrong)",
                re.IGNORECASE,
            ),
            "diagnose": re.compile(
                r"(diagnose|analyze|investigate|check|look\s+at)\s+(.+)",
                re.IGNORECASE,
            ),
            "help": re.compile(
                r"(help|commands?|what\s+can\s+you\s+do|how\s+do\s+i)",
                re.IGNORECASE,
            ),
            "incident_id": re.compile(
                r"(inc-[a-z0-9]+)",
                re.IGNORECASE,
            ),
        }

    async def handle_app_mention(
        self,
        event: dict[str, Any],
        say: Any,
    ) -> ChatOpsResult:
        """Handle @app_mention events.

        Args:
            event: Slack event data
            say: Function to send messages

        Returns:
            Result of handling the mention
        """
        text = event.get("text", "")
        user = event.get("user", "")
        channel = event.get("channel", "")
        thread_ts = event.get("thread_ts") or event.get("ts")

        self.logger.info(
            "App mention received",
            user=user,
            channel=channel,
            text=text[:100],
        )

        # Remove bot mention from text
        if self.bot_user_id:
            text = re.sub(f"<@{self.bot_user_id}>", "", text).strip()

        # Parse intent from natural language
        intent, args = self._parse_intent(text)

        if not intent:
            # Default to help if we can't understand
            await say(
                blocks=format_help(),
                thread_ts=thread_ts,
            )
            return ChatOpsResult.ok("Showed help")

        # Create command context
        context = CommandContext(
            user_id=user,
            user_name=f"<@{user}>",
            channel_id=channel,
            raw_text=text,
        )

        # Execute command
        result = await self.command_handler.handle_command(intent, args, context)

        # Send response
        if result.data.get("blocks"):
            await say(
                blocks=result.data["blocks"],
                thread_ts=thread_ts,
            )
        elif result.data.get("text"):
            await say(
                text=result.data["text"],
                thread_ts=thread_ts,
            )
        else:
            await say(
                text=result.message,
                thread_ts=thread_ts,
            )

        return result

    async def handle_message(
        self,
        event: dict[str, Any],
        say: Any,
    ) -> ChatOpsResult:
        """Handle direct message events.

        Args:
            event: Slack event data
            say: Function to send messages

        Returns:
            Result of handling the message
        """
        # Only handle DMs (channel type "im")
        if event.get("channel_type") != "im":
            return ChatOpsResult.ok("Ignoring non-DM message")

        text = event.get("text", "")
        user = event.get("user", "")
        channel = event.get("channel", "")

        # Ignore bot messages
        if event.get("bot_id"):
            return ChatOpsResult.ok("Ignoring bot message")

        self.logger.info(
            "DM received",
            user=user,
            channel=channel,
            text=text[:100],
        )

        # Parse intent
        intent, args = self._parse_intent(text)

        if not intent:
            await say(
                blocks=format_help(),
            )
            return ChatOpsResult.ok("Showed help for unrecognized message")

        # Create command context
        context = CommandContext(
            user_id=user,
            user_name=f"<@{user}>",
            channel_id=channel,
            raw_text=text,
        )

        # Execute command
        result = await self.command_handler.handle_command(intent, args, context)

        # Send response
        if result.data.get("blocks"):
            await say(blocks=result.data["blocks"])
        elif result.data.get("text"):
            await say(text=result.data["text"])
        else:
            await say(text=result.message)

        return result

    async def handle_reaction_added(
        self,
        event: dict[str, Any],
    ) -> ChatOpsResult:
        """Handle reaction_added events.

        Can be used for quick actions like:
        - :eyes: to acknowledge an incident
        - :white_check_mark: to resolve an incident
        - :fire: to escalate

        Args:
            event: Slack event data

        Returns:
            Result of handling the reaction
        """
        reaction = event.get("reaction", "")
        user = event.get("user", "")
        item = event.get("item", {})
        item_channel = item.get("channel", "")
        item_ts = item.get("ts", "")

        self.logger.info(
            "Reaction added",
            reaction=reaction,
            user=user,
            channel=item_channel,
        )

        # Define reaction actions
        reaction_actions = {
            "eyes": "acknowledge",
            "white_check_mark": "resolve",
            "fire": "escalate",
            "rotating_light": "escalate",
        }

        action = reaction_actions.get(reaction)
        if not action:
            return ChatOpsResult.ok("Reaction not mapped to action")

        # For now, just log the action
        # In a full implementation, we would:
        # 1. Look up the message to find the incident ID
        # 2. Perform the corresponding action
        self.logger.info(
            "Reaction action triggered",
            action=action,
            user=user,
            reaction=reaction,
        )

        return ChatOpsResult.ok(f"Reaction action: {action}")

    async def handle_member_joined_channel(
        self,
        event: dict[str, Any],
        say: Any,
    ) -> ChatOpsResult:
        """Handle member_joined_channel events (for bot).

        Used to introduce the bot when added to a channel.

        Args:
            event: Slack event data
            say: Function to send messages

        Returns:
            Result
        """
        user = event.get("user", "")
        channel = event.get("channel", "")

        # Only respond if it's the bot that joined
        if user != self.bot_user_id:
            return ChatOpsResult.ok("Not bot joining")

        self.logger.info(
            "Bot joined channel",
            channel=channel,
        )

        await say(
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            ":wave: Hi there! I'm *KubeAI-Ops*, your AI-powered incident management assistant.\n\n"
                            "I can help you:\n"
                            "- Monitor cluster health and incidents\n"
                            "- Diagnose service issues with AI\n"
                            "- Execute remediation actions\n"
                            "- Manage incident workflows\n\n"
                            "Type `/kubeai help` or mention me to get started!"
                        ),
                    },
                },
            ],
        )

        return ChatOpsResult.ok("Welcome message sent")

    def _parse_intent(
        self,
        text: str,
    ) -> tuple[str | None, list[str]]:
        """Parse user intent from natural language text.

        Args:
            text: User's message text

        Returns:
            Tuple of (intent, args)
        """
        text = text.strip()

        # Check for explicit commands first (e.g., "status", "incidents")
        words = text.split()
        if words:
            first_word = words[0].lower()
            if first_word in ["status", "incidents", "diagnose", "runbooks", "help"]:
                return first_word, words[1:]

        # Check for incident ID reference
        incident_match = self._patterns["incident_id"].search(text)
        if incident_match:
            return "incidents", [incident_match.group(1)]

        # Check for diagnose pattern
        diagnose_match = self._patterns["diagnose"].search(text)
        if diagnose_match:
            service = diagnose_match.group(2).strip()
            return "diagnose", [service]

        # Check for status keywords
        if self._patterns["status"].search(text):
            return "status", []

        # Check for incidents keywords
        if self._patterns["incidents"].search(text):
            return "incidents", []

        # Check for help keywords
        if self._patterns["help"].search(text):
            return "help", []

        # No recognized intent
        return None, []


class SlackEventRouter:
    """Routes Slack events to appropriate handlers."""

    def __init__(
        self,
        event_handler: SlackEventHandler,
    ) -> None:
        """Initialize event router.

        Args:
            event_handler: Event handler instance
        """
        self.event_handler = event_handler
        self.logger = logger.bind(component="slack_event_router")

    async def route_event(
        self,
        event_type: str,
        event: dict[str, Any],
        say: Any,
    ) -> ChatOpsResult:
        """Route an event to the appropriate handler.

        Args:
            event_type: Type of event
            event: Event data
            say: Function to send messages

        Returns:
            Result of handling the event
        """
        self.logger.debug("Routing event", event_type=event_type)

        handlers = {
            "app_mention": self.event_handler.handle_app_mention,
            "message": self.event_handler.handle_message,
        }

        handler = handlers.get(event_type)
        if handler:
            return await handler(event, say)

        # Handle events without say parameter
        if event_type == "reaction_added":
            return await self.event_handler.handle_reaction_added(event)

        if event_type == "member_joined_channel":
            return await self.event_handler.handle_member_joined_channel(event, say)

        self.logger.debug("Unhandled event type", event_type=event_type)
        return ChatOpsResult.ok(f"Event type {event_type} not handled")
