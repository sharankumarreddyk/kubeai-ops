"""Discord event handlers for KubeAI-Ops bot."""

import re
from typing import TYPE_CHECKING, Any

import discord

import structlog

if TYPE_CHECKING:
    from .bot import KubeAIBot

logger = structlog.get_logger(__name__)


# Patterns for detecting mentions of services or incidents
SERVICE_PATTERN = re.compile(r"\b([\w-]+-service)\b", re.IGNORECASE)
INCIDENT_PATTERN = re.compile(r"\b(inc-[a-f0-9]{8})\b", re.IGNORECASE)


class EventHandler:
    """Handler for Discord events like messages and reactions."""

    def __init__(self, bot: "KubeAIBot") -> None:
        """Initialize the event handler.

        Args:
            bot: KubeAIBot instance
        """
        self.bot = bot
        self._setup_events()

    def _setup_events(self) -> None:
        """Set up event listeners on the bot."""

        @self.bot.event
        async def on_message(message: discord.Message) -> None:
            """Handle incoming messages.

            Args:
                message: Discord message
            """
            # Ignore messages from the bot itself
            if message.author == self.bot.user:
                return

            # Ignore DMs for now
            if not message.guild:
                return

            # Process commands first
            await self.bot.process_commands(message)

            # Handle @mentions
            if self.bot.user and self.bot.user.mentioned_in(message):
                await self._handle_mention(message)
                return

            # Auto-detect incident IDs and provide quick actions
            await self._auto_detect_incidents(message)

        @self.bot.event
        async def on_reaction_add(
            reaction: discord.Reaction,
            user: discord.User | discord.Member,
        ) -> None:
            """Handle reaction additions.

            Args:
                reaction: The reaction added
                user: User who added the reaction
            """
            # Ignore bot's own reactions
            if user == self.bot.user:
                return

            await self._handle_reaction(reaction, user)

        @self.bot.event
        async def on_thread_create(thread: discord.Thread) -> None:
            """Handle new thread creation.

            Args:
                thread: The created thread
            """
            # Auto-join incident threads
            if thread.name.startswith("inc-") or "incident" in thread.name.lower():
                try:
                    await thread.join()
                    logger.info(
                        "Joined incident thread",
                        thread_name=thread.name,
                        thread_id=thread.id,
                    )
                except discord.HTTPException as e:
                    logger.error(
                        "Failed to join thread",
                        thread_name=thread.name,
                        error=str(e),
                    )

    async def _handle_mention(self, message: discord.Message) -> None:
        """Handle @mentions of the bot.

        Args:
            message: Discord message mentioning the bot
        """
        # Remove the mention from the content
        content = message.content
        if self.bot.user:
            content = content.replace(f"<@{self.bot.user.id}>", "").strip()
            content = content.replace(f"<@!{self.bot.user.id}>", "").strip()

        logger.info(
            "Bot mentioned",
            user=message.author.name,
            content=content[:100],
            channel=message.channel.name if hasattr(message.channel, "name") else "DM",
        )

        # Handle natural language queries
        content_lower = content.lower()

        if any(word in content_lower for word in ["help", "commands", "what can you do"]):
            await self._send_help_response(message)

        elif any(word in content_lower for word in ["status", "health", "how is"]):
            await self._send_status_response(message, content)

        elif any(word in content_lower for word in ["incident", "issue", "problem"]):
            await self._send_incident_response(message, content)

        elif any(word in content_lower for word in ["diagnose", "analyze", "check"]):
            await self._send_diagnose_hint(message, content)

        else:
            # Default response
            await self._send_default_response(message)

    async def _send_help_response(self, message: discord.Message) -> None:
        """Send help information when user asks for help.

        Args:
            message: Original message
        """
        from .formatters import format_help_embed

        embed = format_help_embed()
        await message.reply(embed=embed)

    async def _send_status_response(
        self,
        message: discord.Message,
        content: str,
    ) -> None:
        """Send status information based on the query.

        Args:
            message: Original message
            content: Processed message content
        """
        # Check if a specific namespace is mentioned
        namespace = None
        if "namespace" in content.lower():
            # Try to extract namespace name
            words = content.split()
            for i, word in enumerate(words):
                if word.lower() == "namespace" and i + 1 < len(words):
                    namespace = words[i + 1].strip("`'\"")
                    break

        # Provide hint to use slash command
        await message.reply(
            f"Use `/status{' ' + namespace if namespace else ''}` for cluster health status!\n"
            "Tip: Slash commands provide interactive features like buttons and dropdowns."
        )

    async def _send_incident_response(
        self,
        message: discord.Message,
        content: str,
    ) -> None:
        """Send incident information based on the query.

        Args:
            message: Original message
            content: Processed message content
        """
        # Check for incident ID
        match = INCIDENT_PATTERN.search(content)
        if match:
            incident_id = match.group(1)
            await message.reply(
                f"Use `/incident {incident_id}` to see incident details with action buttons!"
            )
        else:
            await message.reply(
                "Use `/incidents` to see active incidents, "
                "or `/incident <id>` for specific incident details!"
            )

    async def _send_diagnose_hint(
        self,
        message: discord.Message,
        content: str,
    ) -> None:
        """Hint to use the diagnose command.

        Args:
            message: Original message
            content: Processed message content
        """
        # Try to extract service name
        match = SERVICE_PATTERN.search(content)
        service_name = match.group(1) if match else "<service-name>"

        await message.reply(
            f"Use `/diagnose {service_name}` to run AI-powered diagnosis!\n"
            "The bot will analyze metrics, logs, and patterns to identify issues."
        )

    async def _send_default_response(self, message: discord.Message) -> None:
        """Send a default response when query is not understood.

        Args:
            message: Original message
        """
        await message.reply(
            "I'm KubeAI-Ops, your incident management assistant!\n\n"
            "**Quick Commands:**\n"
            "\u2022 `/status` - Cluster health\n"
            "\u2022 `/incidents` - Active incidents\n"
            "\u2022 `/diagnose <service>` - AI diagnosis\n"
            "\u2022 `/help` - Full command list\n\n"
            "You can also ask me about incidents, services, or cluster status!"
        )

    async def _auto_detect_incidents(self, message: discord.Message) -> None:
        """Auto-detect incident IDs in messages and provide quick info.

        Args:
            message: Discord message
        """
        # Only in specific channels to avoid spam
        if not hasattr(message.channel, "name"):
            return

        channel_name = message.channel.name.lower()
        if not any(x in channel_name for x in ["incident", "alert", "oncall", "sre"]):
            return

        # Find incident IDs
        matches = INCIDENT_PATTERN.findall(message.content)
        if not matches:
            return

        # Only react, don't reply (to avoid spam)
        for incident_id in matches[:1]:  # Only first incident
            try:
                # Add reaction to indicate incident was detected
                await message.add_reaction("\U0001F4CB")  # Clipboard
            except discord.HTTPException:
                pass

    async def _handle_reaction(
        self,
        reaction: discord.Reaction,
        user: discord.User | discord.Member,
    ) -> None:
        """Handle reactions to messages.

        Args:
            reaction: The reaction
            user: User who reacted
        """
        message = reaction.message

        # Check for specific reaction-based actions
        emoji = str(reaction.emoji)

        # Eye emoji to show more details
        if emoji == "\U0001F441\uFE0F":
            # Check if message contains an incident ID
            match = INCIDENT_PATTERN.search(message.content)
            if match:
                incident_id = match.group(1)
                logger.info(
                    "Quick view requested via reaction",
                    incident_id=incident_id,
                    user=user.name,
                )
                # TODO: Send ephemeral message with incident details

        # Checkmark to acknowledge
        elif emoji == "\u2705" and message.author == self.bot.user:
            # If reacting to bot's incident message, treat as acknowledgment
            match = INCIDENT_PATTERN.search(message.content) or \
                (message.embeds and INCIDENT_PATTERN.search(str(message.embeds[0].footer.text or "")))

            if match:
                # This is handled by button views now
                pass


def setup_events(bot: "KubeAIBot") -> EventHandler:
    """Set up event handlers for the bot.

    Args:
        bot: KubeAIBot instance

    Returns:
        Configured EventHandler
    """
    return EventHandler(bot)
