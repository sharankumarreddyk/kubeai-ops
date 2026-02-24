"""Discord interaction handlers for button clicks and select menus."""

from typing import TYPE_CHECKING, Any

import discord

import structlog

if TYPE_CHECKING:
    from .bot import KubeAIBot

logger = structlog.get_logger(__name__)


class InteractionHandler:
    """Handler for Discord interactions (buttons, selects, modals)."""

    def __init__(self, bot: "KubeAIBot") -> None:
        """Initialize the interaction handler.

        Args:
            bot: KubeAIBot instance
        """
        self.bot = bot
        self._setup_handlers()

    def _setup_handlers(self) -> None:
        """Set up interaction handlers on the bot."""

        @self.bot.tree.error
        async def on_app_command_error(
            interaction: discord.Interaction,
            error: discord.app_commands.AppCommandError,
        ) -> None:
            """Handle slash command errors.

            Args:
                interaction: Discord interaction
                error: The error that occurred
            """
            await self._handle_command_error(interaction, error)

        # Handle persistent view interactions
        @self.bot.event
        async def on_interaction(interaction: discord.Interaction) -> None:
            """Handle all interactions for persistent views.

            Args:
                interaction: Discord interaction
            """
            # Only handle component interactions (buttons, selects)
            if interaction.type != discord.InteractionType.component:
                return

            # Get custom_id
            custom_id = interaction.data.get("custom_id", "") if interaction.data else ""

            # Route to appropriate handler
            await self._route_interaction(interaction, custom_id)

    async def _handle_command_error(
        self,
        interaction: discord.Interaction,
        error: discord.app_commands.AppCommandError,
    ) -> None:
        """Handle slash command errors with user feedback.

        Args:
            interaction: Discord interaction
            error: The error that occurred
        """
        logger.error(
            "Slash command error",
            command=interaction.command.name if interaction.command else "unknown",
            user=interaction.user.name,
            error=str(error),
        )

        # Determine error message
        if isinstance(error, discord.app_commands.CommandOnCooldown):
            message = f"Command on cooldown. Try again in {error.retry_after:.1f}s"
        elif isinstance(error, discord.app_commands.MissingPermissions):
            message = "You don't have permission to use this command."
        elif isinstance(error, discord.app_commands.BotMissingPermissions):
            message = f"I'm missing permissions: {', '.join(error.missing_permissions)}"
        elif isinstance(error, discord.app_commands.CheckFailure):
            message = "You don't have access to this command."
        else:
            message = "An error occurred while processing your command."

        # Send error response
        try:
            if interaction.response.is_done():
                await interaction.followup.send(
                    f"\u274C {message}",
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    f"\u274C {message}",
                    ephemeral=True,
                )
        except discord.HTTPException:
            pass

    async def _route_interaction(
        self,
        interaction: discord.Interaction,
        custom_id: str,
    ) -> None:
        """Route interactions to appropriate handlers based on custom_id.

        Args:
            interaction: Discord interaction
            custom_id: Component custom ID
        """
        # Parse custom_id format: action_type:resource_id
        parts = custom_id.split(":", 1)
        action = parts[0]
        resource_id = parts[1] if len(parts) > 1 else None

        logger.debug(
            "Routing interaction",
            action=action,
            resource_id=resource_id,
            user=interaction.user.name,
        )

        # Route to specific handlers
        handlers = {
            "incident_ack": self._handle_incident_ack,
            "incident_restart": self._handle_incident_restart,
            "incident_escalate": self._handle_incident_escalate,
            "incident_resolve": self._handle_incident_resolve,
            "diagnosis_apply": self._handle_diagnosis_apply,
            "diagnosis_incident": self._handle_diagnosis_incident,
            "pagination_prev": self._handle_pagination,
            "pagination_next": self._handle_pagination,
        }

        handler = handlers.get(action)
        if handler:
            await handler(interaction, resource_id)
        else:
            # Unknown interaction - let views handle it
            logger.debug(
                "Unknown interaction, passing to views",
                custom_id=custom_id,
            )

    async def _handle_incident_ack(
        self,
        interaction: discord.Interaction,
        incident_id: str | None,
    ) -> None:
        """Handle incident acknowledgment from persistent button.

        Args:
            interaction: Discord interaction
            incident_id: Incident identifier
        """
        if not incident_id:
            await interaction.response.send_message(
                "Invalid incident ID",
                ephemeral=True,
            )
            return

        await interaction.response.defer()

        logger.info(
            "Incident acknowledged via persistent button",
            incident_id=incident_id,
            user=interaction.user.name,
        )

        try:
            # Call backend to acknowledge
            await self._acknowledge_incident(incident_id, interaction.user.name)

            await interaction.followup.send(
                f"\u2705 Incident `{incident_id}` acknowledged by {interaction.user.mention}",
            )

            # Update the original message if possible
            if interaction.message:
                # Find and disable the acknowledge button
                view = discord.ui.View.from_message(interaction.message)
                for item in view.children:
                    if isinstance(item, discord.ui.Button) and item.custom_id == f"incident_ack:{incident_id}":
                        item.disabled = True
                        item.label = "Acknowledged"

                await interaction.message.edit(view=view)

        except Exception as e:
            logger.error(
                "Failed to acknowledge incident",
                incident_id=incident_id,
                error=str(e),
            )
            await interaction.followup.send(
                f"Failed to acknowledge: {e}",
                ephemeral=True,
            )

    async def _handle_incident_restart(
        self,
        interaction: discord.Interaction,
        incident_id: str | None,
    ) -> None:
        """Handle pod restart request from persistent button.

        Args:
            interaction: Discord interaction
            incident_id: Incident identifier
        """
        from .views import ConfirmationView

        if not incident_id:
            await interaction.response.send_message(
                "Invalid incident ID",
                ephemeral=True,
            )
            return

        # Show confirmation
        view = ConfirmationView(
            action="restart_pod",
            incident_id=incident_id,
            user_id=interaction.user.id,
        )

        await interaction.response.send_message(
            f"\u26A0\uFE0F **Confirm Pod Restart**\n"
            f"Incident: `{incident_id}`\n"
            f"Are you sure?",
            view=view,
            ephemeral=True,
        )

    async def _handle_incident_escalate(
        self,
        interaction: discord.Interaction,
        incident_id: str | None,
    ) -> None:
        """Handle incident escalation from persistent button.

        Args:
            interaction: Discord interaction
            incident_id: Incident identifier
        """
        from .views import EscalationModal

        if not incident_id:
            await interaction.response.send_message(
                "Invalid incident ID",
                ephemeral=True,
            )
            return

        modal = EscalationModal(incident_id)
        await interaction.response.send_modal(modal)

    async def _handle_incident_resolve(
        self,
        interaction: discord.Interaction,
        incident_id: str | None,
    ) -> None:
        """Handle incident resolution from persistent button.

        Args:
            interaction: Discord interaction
            incident_id: Incident identifier
        """
        from .views import ResolutionModal

        if not incident_id:
            await interaction.response.send_message(
                "Invalid incident ID",
                ephemeral=True,
            )
            return

        modal = ResolutionModal(incident_id)
        await interaction.response.send_modal(modal)

    async def _handle_diagnosis_apply(
        self,
        interaction: discord.Interaction,
        service: str | None,
    ) -> None:
        """Handle applying diagnosis recommendation.

        Args:
            interaction: Discord interaction
            service: Service name
        """
        from .views import ConfirmationView

        if not service:
            await interaction.response.send_message(
                "Invalid service",
                ephemeral=True,
            )
            return

        view = ConfirmationView(
            action="apply_recommendation",
            incident_id=service,
            user_id=interaction.user.id,
        )

        await interaction.response.send_message(
            f"\u26A0\uFE0F **Confirm Apply Recommendation**\n"
            f"Service: `{service}`\n"
            f"Are you sure?",
            view=view,
            ephemeral=True,
        )

    async def _handle_diagnosis_incident(
        self,
        interaction: discord.Interaction,
        service: str | None,
    ) -> None:
        """Handle creating incident from diagnosis.

        Args:
            interaction: Discord interaction
            service: Service name
        """
        await interaction.response.defer()

        if not service:
            await interaction.followup.send(
                "Invalid service",
                ephemeral=True,
            )
            return

        logger.info(
            "Creating incident from diagnosis",
            service=service,
            user=interaction.user.name,
        )

        try:
            incident_id = await self._create_incident(service)

            await interaction.followup.send(
                f"\U0001F4CB Incident `{incident_id}` created for `{service}`",
            )

        except Exception as e:
            logger.error(
                "Failed to create incident",
                service=service,
                error=str(e),
            )
            await interaction.followup.send(
                f"Failed to create incident: {e}",
                ephemeral=True,
            )

    async def _handle_pagination(
        self,
        interaction: discord.Interaction,
        page_info: str | None,
    ) -> None:
        """Handle pagination button clicks.

        Args:
            interaction: Discord interaction
            page_info: Page information (format: resource_type:current_page)
        """
        if not page_info:
            return

        parts = page_info.split(":")
        if len(parts) < 2:
            return

        resource_type = parts[0]
        current_page = int(parts[1])
        direction = interaction.data.get("custom_id", "").split(":")[0]

        new_page = current_page + 1 if "next" in direction else current_page - 1

        logger.debug(
            "Pagination requested",
            resource_type=resource_type,
            from_page=current_page,
            to_page=new_page,
        )

        # TODO: Fetch data and update embed
        await interaction.response.send_message(
            f"Loading page {new_page}...",
            ephemeral=True,
        )

    async def _acknowledge_incident(
        self,
        incident_id: str,
        user_name: str,
    ) -> None:
        """Acknowledge an incident in the backend.

        Args:
            incident_id: Incident identifier
            user_name: User who acknowledged
        """
        # TODO: Integrate with actual incident service
        pass

    async def _create_incident(self, service: str) -> str:
        """Create an incident from diagnosis.

        Args:
            service: Service name

        Returns:
            Created incident ID
        """
        # TODO: Integrate with actual incident service
        import uuid

        return f"inc-{uuid.uuid4().hex[:8]}"


def setup_interactions(bot: "KubeAIBot") -> InteractionHandler:
    """Set up interaction handlers for the bot.

    Args:
        bot: KubeAIBot instance

    Returns:
        Configured InteractionHandler
    """
    return InteractionHandler(bot)
