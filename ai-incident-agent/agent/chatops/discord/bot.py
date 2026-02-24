"""Discord.py bot setup for KubeAI-Ops incident management."""

import asyncio
import signal
from datetime import datetime, timezone
from typing import Any, TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import structlog

if TYPE_CHECKING:
    from ...config import Settings

logger = structlog.get_logger(__name__)


class KubeAIBot(commands.Bot):
    """KubeAI-Ops Discord bot for incident management.

    Provides slash commands, interactive buttons, and real-time
    incident notifications through Discord.
    """

    def __init__(self, settings: "Settings") -> None:
        """Initialize the KubeAI Discord bot.

        Args:
            settings: Application settings containing Discord configuration
        """
        intents = discord.Intents.default()
        intents.message_content = True
        intents.guilds = True
        intents.guild_messages = True

        super().__init__(
            command_prefix="!",
            intents=intents,
            description="KubeAI-Ops Incident Management Bot",
        )

        self.settings = settings
        self.start_time: datetime | None = None
        self._notification_channel: discord.TextChannel | None = None
        self._ready_event = asyncio.Event()
        self._shutdown_event = asyncio.Event()

        # Track message timestamps for incident threads
        self._incident_threads: dict[str, int] = {}

        logger.info(
            "KubeAIBot initialized",
            guild_id=getattr(settings, "discord_guild_id", None),
        )

    async def setup_hook(self) -> None:
        """Called when the bot is starting up.

        This is where we sync slash commands and set up cogs.
        """
        from .commands import IncidentCommands, StatusCommands, DiagnoseCommands

        # Add command cogs
        await self.add_cog(StatusCommands(self))
        await self.add_cog(IncidentCommands(self))
        await self.add_cog(DiagnoseCommands(self))

        # Sync commands
        guild_id = getattr(self.settings, "discord_guild_id", None)

        if guild_id:
            # Sync to specific guild for faster updates during development
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            logger.info("Synced commands to guild", guild_id=guild_id)
        else:
            # Sync globally (takes up to 1 hour to propagate)
            await self.tree.sync()
            logger.info("Synced commands globally")

    async def on_ready(self) -> None:
        """Called when the bot has successfully connected to Discord."""
        self.start_time = datetime.now(timezone.utc)
        self._ready_event.set()

        logger.info(
            "Discord bot connected",
            user=str(self.user),
            user_id=self.user.id if self.user else None,
            guild_count=len(self.guilds),
        )

        # Set bot presence
        activity = discord.Activity(
            type=discord.ActivityType.watching,
            name="cluster health",
        )
        await self.change_presence(activity=activity, status=discord.Status.online)

        # Get notification channel
        channel_id = getattr(self.settings, "discord_notification_channel_id", None)
        if channel_id:
            try:
                channel = self.get_channel(int(channel_id))
                if isinstance(channel, discord.TextChannel):
                    self._notification_channel = channel
                    logger.info(
                        "Notification channel configured",
                        channel_name=channel.name,
                        channel_id=channel_id,
                    )
            except Exception as e:
                logger.error(
                    "Failed to get notification channel",
                    channel_id=channel_id,
                    error=str(e),
                )

    async def on_guild_join(self, guild: discord.Guild) -> None:
        """Called when the bot joins a new guild."""
        logger.info(
            "Bot joined guild",
            guild_name=guild.name,
            guild_id=guild.id,
            member_count=guild.member_count,
        )

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        """Called when the bot is removed from a guild."""
        logger.info(
            "Bot removed from guild",
            guild_name=guild.name,
            guild_id=guild.id,
        )

    async def on_error(self, event_method: str, *args: Any, **kwargs: Any) -> None:
        """Global error handler for events."""
        logger.exception(
            "Unhandled exception in event",
            event=event_method,
        )

    async def on_command_error(
        self,
        ctx: commands.Context,
        error: commands.CommandError,
    ) -> None:
        """Error handler for text commands."""
        if isinstance(error, commands.CommandNotFound):
            return

        logger.error(
            "Command error",
            command=ctx.command.name if ctx.command else "unknown",
            error=str(error),
        )

        await ctx.send(
            f"An error occurred: {error}",
            delete_after=10,
        )

    async def wait_until_ready_with_timeout(self, timeout: float = 30.0) -> bool:
        """Wait for bot to be ready with timeout.

        Args:
            timeout: Maximum seconds to wait

        Returns:
            True if ready, False if timeout
        """
        try:
            await asyncio.wait_for(self._ready_event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    @property
    def notification_channel(self) -> discord.TextChannel | None:
        """Get the configured notification channel."""
        return self._notification_channel

    @property
    def uptime(self) -> float:
        """Get bot uptime in seconds."""
        if self.start_time:
            return (datetime.now(timezone.utc) - self.start_time).total_seconds()
        return 0.0

    async def send_notification(
        self,
        embed: discord.Embed,
        view: discord.ui.View | None = None,
        channel: discord.TextChannel | None = None,
    ) -> discord.Message | None:
        """Send a notification to the configured channel.

        Args:
            embed: Discord embed to send
            view: Optional view with interactive components
            channel: Optional channel override

        Returns:
            The sent message or None if failed
        """
        target_channel = channel or self._notification_channel

        if not target_channel:
            logger.warning("No notification channel configured")
            return None

        try:
            message = await target_channel.send(embed=embed, view=view)
            logger.info(
                "Notification sent",
                channel_name=target_channel.name,
                message_id=message.id,
            )
            return message
        except discord.Forbidden:
            logger.error(
                "Missing permissions to send notification",
                channel_name=target_channel.name,
            )
        except discord.HTTPException as e:
            logger.error(
                "Failed to send notification",
                channel_name=target_channel.name,
                error=str(e),
            )
        return None

    async def update_notification(
        self,
        message: discord.Message,
        embed: discord.Embed,
        view: discord.ui.View | None = None,
    ) -> bool:
        """Update an existing notification message.

        Args:
            message: Message to update
            embed: New embed content
            view: Optional new view

        Returns:
            True if successful, False otherwise
        """
        try:
            await message.edit(embed=embed, view=view)
            return True
        except discord.HTTPException as e:
            logger.error(
                "Failed to update notification",
                message_id=message.id,
                error=str(e),
            )
            return False

    def track_incident_thread(self, incident_id: str, message_id: int) -> None:
        """Track a message ID for an incident thread.

        Args:
            incident_id: Incident identifier
            message_id: Discord message ID
        """
        self._incident_threads[incident_id] = message_id

    def get_incident_thread(self, incident_id: str) -> int | None:
        """Get the message ID for an incident thread.

        Args:
            incident_id: Incident identifier

        Returns:
            Message ID if tracked, None otherwise
        """
        return self._incident_threads.get(incident_id)

    async def graceful_shutdown(self) -> None:
        """Perform graceful shutdown of the bot."""
        logger.info("Initiating graceful shutdown")
        self._shutdown_event.set()

        # Update presence to show shutting down
        try:
            await self.change_presence(
                status=discord.Status.idle,
                activity=discord.Activity(
                    type=discord.ActivityType.playing,
                    name="shutting down...",
                ),
            )
        except Exception:
            pass

        # Close the connection
        await self.close()
        logger.info("Discord bot shutdown complete")


def create_discord_bot(settings: "Settings") -> KubeAIBot:
    """Factory function to create a configured Discord bot.

    Args:
        settings: Application settings

    Returns:
        Configured KubeAIBot instance
    """
    return KubeAIBot(settings)


async def run_bot(bot: KubeAIBot, token: str) -> None:
    """Run the Discord bot with proper signal handling.

    Args:
        bot: KubeAIBot instance
        token: Discord bot token
    """
    loop = asyncio.get_event_loop()

    # Set up signal handlers for graceful shutdown
    def signal_handler() -> None:
        asyncio.create_task(bot.graceful_shutdown())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, signal_handler)
        except NotImplementedError:
            # Windows doesn't support add_signal_handler
            pass

    try:
        await bot.start(token)
    except discord.LoginFailure:
        logger.error("Invalid Discord bot token")
        raise
    except Exception as e:
        logger.error("Bot error", error=str(e))
        raise
    finally:
        if not bot.is_closed():
            await bot.close()
