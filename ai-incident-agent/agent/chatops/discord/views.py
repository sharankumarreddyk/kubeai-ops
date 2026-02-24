"""Discord UI Views with interactive buttons and modals for KubeAI-Ops."""

from typing import TYPE_CHECKING, Any

import discord
from discord import ui

import structlog

if TYPE_CHECKING:
    from .bot import KubeAIBot

logger = structlog.get_logger(__name__)


class IncidentActionsView(ui.View):
    """Interactive view with action buttons for incident management."""

    def __init__(
        self,
        incident_id: str,
        bot: "KubeAIBot | None" = None,
        timeout: float = 300.0,
    ) -> None:
        """Initialize incident actions view.

        Args:
            incident_id: Incident identifier
            bot: KubeAIBot instance for accessing services
            timeout: View timeout in seconds (default: 5 minutes)
        """
        super().__init__(timeout=timeout)
        self.incident_id = incident_id
        self.bot = bot

    @ui.button(
        label="Acknowledge",
        style=discord.ButtonStyle.secondary,
        emoji="\u2705",  # Check mark
        custom_id="incident_acknowledge",
    )
    async def acknowledge(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Acknowledge the incident.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer()

        logger.info(
            "Incident acknowledged via Discord",
            incident_id=self.incident_id,
            user=interaction.user.name,
        )

        try:
            # Call backend to acknowledge
            await self._acknowledge_incident(
                self.incident_id,
                interaction.user.name,
            )

            # Disable the button after use
            button.disabled = True
            button.label = "Acknowledged"

            await interaction.followup.send(
                f"\u2705 Incident `{self.incident_id}` acknowledged by {interaction.user.mention}",
                ephemeral=False,
            )

            # Update the original message with disabled button
            await interaction.message.edit(view=self)

        except Exception as e:
            logger.error(
                "Failed to acknowledge incident",
                incident_id=self.incident_id,
                error=str(e),
            )
            await interaction.followup.send(
                f"Failed to acknowledge incident: {e}",
                ephemeral=True,
            )

    @ui.button(
        label="Restart Pod",
        style=discord.ButtonStyle.primary,
        emoji="\U0001F504",  # Counterclockwise arrows
        custom_id="incident_restart_pod",
    )
    async def restart_pod(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Initiate pod restart remediation.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer()

        logger.info(
            "Pod restart requested via Discord",
            incident_id=self.incident_id,
            user=interaction.user.name,
        )

        try:
            # Show confirmation first
            confirm_view = ConfirmationView(
                action="restart_pod",
                incident_id=self.incident_id,
                user_id=interaction.user.id,
            )

            await interaction.followup.send(
                f"\u26A0\uFE0F **Confirm Pod Restart**\n"
                f"Are you sure you want to restart the affected pod for incident `{self.incident_id}`?",
                view=confirm_view,
                ephemeral=True,
            )

        except Exception as e:
            logger.error(
                "Failed to initiate pod restart",
                incident_id=self.incident_id,
                error=str(e),
            )
            await interaction.followup.send(
                f"Failed to initiate pod restart: {e}",
                ephemeral=True,
            )

    @ui.button(
        label="Scale Up",
        style=discord.ButtonStyle.primary,
        emoji="\u2B06\uFE0F",  # Up arrow
        custom_id="incident_scale_up",
    )
    async def scale_up(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Scale up the service.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer(ephemeral=True)

        # Show modal for scale configuration
        modal = ScaleModal(self.incident_id, "up")
        await interaction.response.send_modal(modal)

    @ui.button(
        label="Escalate",
        style=discord.ButtonStyle.danger,
        emoji="\u2B06\uFE0F",  # Up arrow
        custom_id="incident_escalate",
    )
    async def escalate(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Escalate the incident.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        # Show escalation modal
        modal = EscalationModal(self.incident_id)
        await interaction.response.send_modal(modal)

    @ui.button(
        label="View Logs",
        style=discord.ButtonStyle.secondary,
        emoji="\U0001F4DC",  # Scroll
        custom_id="incident_view_logs",
        row=1,
    )
    async def view_logs(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """View recent logs for the incident.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer(ephemeral=True)

        logger.info(
            "Viewing logs via Discord",
            incident_id=self.incident_id,
            user=interaction.user.name,
        )

        try:
            logs = await self._get_incident_logs(self.incident_id)

            # Format logs embed
            embed = discord.Embed(
                title=f"Recent Logs for {self.incident_id}",
                description=f"```\n{logs[:3900]}\n```" if logs else "No logs available",
                color=discord.Color.dark_grey(),
            )

            await interaction.followup.send(embed=embed, ephemeral=True)

        except Exception as e:
            logger.error(
                "Failed to fetch logs",
                incident_id=self.incident_id,
                error=str(e),
            )
            await interaction.followup.send(
                f"Failed to fetch logs: {e}",
                ephemeral=True,
            )

    @ui.button(
        label="Resolve",
        style=discord.ButtonStyle.success,
        emoji="\u2714\uFE0F",  # Heavy check mark
        custom_id="incident_resolve",
        row=1,
    )
    async def resolve(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Mark the incident as resolved.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        modal = ResolutionModal(self.incident_id)
        await interaction.response.send_modal(modal)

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

    async def _get_incident_logs(self, incident_id: str) -> str:
        """Fetch logs for an incident.

        Args:
            incident_id: Incident identifier

        Returns:
            Log content string
        """
        # TODO: Integrate with actual log service
        return (
            "2024-01-15 10:30:15 [ERROR] Connection timeout to database\n"
            "2024-01-15 10:30:16 [WARN] Retrying connection (attempt 2/3)\n"
            "2024-01-15 10:30:17 [ERROR] Connection timeout to database\n"
            "2024-01-15 10:30:18 [WARN] Retrying connection (attempt 3/3)\n"
            "2024-01-15 10:30:19 [ERROR] Max retries exceeded\n"
        )

    async def on_timeout(self) -> None:
        """Called when the view times out."""
        logger.debug(
            "Incident view timed out",
            incident_id=self.incident_id,
        )


class DiagnosisActionsView(ui.View):
    """Interactive view for diagnosis results with action buttons."""

    def __init__(
        self,
        service: str,
        analysis: dict[str, Any],
        bot: "KubeAIBot | None" = None,
        timeout: float = 300.0,
    ) -> None:
        """Initialize diagnosis actions view.

        Args:
            service: Service name that was diagnosed
            analysis: Analysis result dictionary
            bot: KubeAIBot instance
            timeout: View timeout in seconds
        """
        super().__init__(timeout=timeout)
        self.service = service
        self.analysis = analysis
        self.bot = bot

    @ui.button(
        label="Apply Recommendation",
        style=discord.ButtonStyle.success,
        emoji="\U0001F527",  # Wrench
        custom_id="diagnosis_apply",
    )
    async def apply_recommendation(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Apply the recommended fix.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer()

        recommendation = self.analysis.get("recommendation", "No recommendation")

        logger.info(
            "Applying diagnosis recommendation",
            service=self.service,
            user=interaction.user.name,
        )

        # Show confirmation
        confirm_view = ConfirmationView(
            action="apply_recommendation",
            incident_id=self.service,
            user_id=interaction.user.id,
            data={"recommendation": recommendation},
        )

        await interaction.followup.send(
            f"\u26A0\uFE0F **Confirm Apply Recommendation**\n\n"
            f"Service: `{self.service}`\n"
            f"Recommendation:\n{recommendation}\n\n"
            f"Are you sure you want to apply this?",
            view=confirm_view,
            ephemeral=True,
        )

    @ui.button(
        label="Create Incident",
        style=discord.ButtonStyle.primary,
        emoji="\U0001F4CB",  # Clipboard
        custom_id="diagnosis_create_incident",
    )
    async def create_incident(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Create an incident from the diagnosis.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer()

        logger.info(
            "Creating incident from diagnosis",
            service=self.service,
            user=interaction.user.name,
        )

        try:
            # Create incident
            incident_id = await self._create_incident_from_diagnosis()

            button.disabled = True
            button.label = "Incident Created"
            await interaction.message.edit(view=self)

            await interaction.followup.send(
                f"\U0001F4CB Incident `{incident_id}` created from diagnosis\n"
                f"Service: `{self.service}`\n"
                f"Created by: {interaction.user.mention}",
            )

        except Exception as e:
            logger.error(
                "Failed to create incident from diagnosis",
                service=self.service,
                error=str(e),
            )
            await interaction.followup.send(
                f"Failed to create incident: {e}",
                ephemeral=True,
            )

    @ui.button(
        label="Run Deeper Analysis",
        style=discord.ButtonStyle.secondary,
        emoji="\U0001F50D",  # Magnifying glass
        custom_id="diagnosis_deeper",
    )
    async def deeper_analysis(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Request a deeper analysis.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer()

        logger.info(
            "Requesting deeper analysis",
            service=self.service,
            user=interaction.user.name,
        )

        await interaction.followup.send(
            f"\U0001F50D Running deeper analysis on `{self.service}`...\n"
            "This may take a few minutes. You will be notified when complete.",
            ephemeral=True,
        )

        # TODO: Trigger deeper analysis in background

    @ui.button(
        label="Share in Channel",
        style=discord.ButtonStyle.secondary,
        emoji="\U0001F4E2",  # Loudspeaker
        custom_id="diagnosis_share",
    )
    async def share_in_channel(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Share the diagnosis in the channel (not ephemeral).

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        await interaction.response.defer(ephemeral=True)

        # Get the original embed and post it to the channel
        if interaction.message and interaction.message.embeds:
            embed = interaction.message.embeds[0]
            await interaction.channel.send(
                content=f"Diagnosis shared by {interaction.user.mention}",
                embed=embed,
            )
            await interaction.followup.send(
                "Diagnosis shared in channel!",
                ephemeral=True,
            )

    async def _create_incident_from_diagnosis(self) -> str:
        """Create an incident from the diagnosis results.

        Returns:
            Created incident ID
        """
        # TODO: Integrate with actual incident service
        import uuid

        return f"inc-{uuid.uuid4().hex[:8]}"


class EscalationModal(ui.Modal, title="Escalate Incident"):
    """Modal for escalating an incident with reason."""

    reason = ui.TextInput(
        label="Escalation Reason",
        style=discord.TextStyle.paragraph,
        placeholder="Describe why this incident needs to be escalated...",
        required=True,
        max_length=1000,
    )

    team = ui.TextInput(
        label="Escalate To",
        style=discord.TextStyle.short,
        placeholder="e.g., platform-team, sre-oncall",
        required=False,
        max_length=100,
    )

    priority = ui.TextInput(
        label="Suggested Priority",
        style=discord.TextStyle.short,
        placeholder="P1, P2, P3, or P4",
        required=False,
        max_length=5,
    )

    def __init__(self, incident_id: str) -> None:
        """Initialize escalation modal.

        Args:
            incident_id: Incident to escalate
        """
        super().__init__()
        self.incident_id = incident_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Handle modal submission.

        Args:
            interaction: Discord interaction
        """
        logger.info(
            "Incident escalated via Discord",
            incident_id=self.incident_id,
            user=interaction.user.name,
            reason=self.reason.value[:100],
            team=self.team.value,
        )

        # TODO: Call backend to escalate incident
        await self._escalate_incident(
            self.incident_id,
            self.reason.value,
            self.team.value or "sre-oncall",
            self.priority.value or "P2",
            interaction.user.name,
        )

        # Send confirmation
        embed = discord.Embed(
            title="\u2B06\uFE0F Incident Escalated",
            color=discord.Color.orange(),
        )
        embed.add_field(name="Incident", value=self.incident_id, inline=True)
        embed.add_field(name="Escalated To", value=self.team.value or "sre-oncall", inline=True)
        embed.add_field(name="Priority", value=self.priority.value or "P2", inline=True)
        embed.add_field(name="Reason", value=self.reason.value[:500], inline=False)
        embed.set_footer(text=f"Escalated by {interaction.user.name}")

        await interaction.response.send_message(embed=embed)

    async def _escalate_incident(
        self,
        incident_id: str,
        reason: str,
        team: str,
        priority: str,
        user: str,
    ) -> None:
        """Escalate an incident in the backend.

        Args:
            incident_id: Incident identifier
            reason: Escalation reason
            team: Team to escalate to
            priority: Suggested priority
            user: User who escalated
        """
        # TODO: Integrate with actual incident service
        pass

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
    ) -> None:
        """Handle modal errors.

        Args:
            interaction: Discord interaction
            error: The error that occurred
        """
        logger.error(
            "Escalation modal error",
            incident_id=self.incident_id,
            error=str(error),
        )
        await interaction.response.send_message(
            f"Failed to escalate incident: {error}",
            ephemeral=True,
        )


class ResolutionModal(ui.Modal, title="Resolve Incident"):
    """Modal for resolving an incident with resolution notes."""

    resolution = ui.TextInput(
        label="Resolution Summary",
        style=discord.TextStyle.paragraph,
        placeholder="Describe how the incident was resolved...",
        required=True,
        max_length=2000,
    )

    root_cause = ui.TextInput(
        label="Root Cause (Optional)",
        style=discord.TextStyle.paragraph,
        placeholder="What was the root cause?",
        required=False,
        max_length=1000,
    )

    follow_up = ui.TextInput(
        label="Follow-up Actions (Optional)",
        style=discord.TextStyle.paragraph,
        placeholder="Any follow-up actions needed?",
        required=False,
        max_length=500,
    )

    def __init__(self, incident_id: str) -> None:
        """Initialize resolution modal.

        Args:
            incident_id: Incident to resolve
        """
        super().__init__()
        self.incident_id = incident_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Handle modal submission.

        Args:
            interaction: Discord interaction
        """
        logger.info(
            "Incident resolved via Discord",
            incident_id=self.incident_id,
            user=interaction.user.name,
        )

        # TODO: Call backend to resolve incident
        await self._resolve_incident(
            self.incident_id,
            self.resolution.value,
            self.root_cause.value,
            self.follow_up.value,
            interaction.user.name,
        )

        # Send confirmation
        embed = discord.Embed(
            title="\u2714\uFE0F Incident Resolved",
            color=discord.Color.green(),
        )
        embed.add_field(name="Incident", value=self.incident_id, inline=False)
        embed.add_field(name="Resolution", value=self.resolution.value[:500], inline=False)

        if self.root_cause.value:
            embed.add_field(
                name="Root Cause",
                value=self.root_cause.value[:500],
                inline=False,
            )

        if self.follow_up.value:
            embed.add_field(
                name="Follow-up Actions",
                value=self.follow_up.value[:500],
                inline=False,
            )

        embed.set_footer(text=f"Resolved by {interaction.user.name}")

        await interaction.response.send_message(embed=embed)

    async def _resolve_incident(
        self,
        incident_id: str,
        resolution: str,
        root_cause: str | None,
        follow_up: str | None,
        user: str,
    ) -> None:
        """Resolve an incident in the backend.

        Args:
            incident_id: Incident identifier
            resolution: Resolution summary
            root_cause: Optional root cause
            follow_up: Optional follow-up actions
            user: User who resolved
        """
        # TODO: Integrate with actual incident service
        pass

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
    ) -> None:
        """Handle modal errors."""
        logger.error(
            "Resolution modal error",
            incident_id=self.incident_id,
            error=str(error),
        )
        await interaction.response.send_message(
            f"Failed to resolve incident: {error}",
            ephemeral=True,
        )


class ScaleModal(ui.Modal, title="Scale Service"):
    """Modal for scaling a service."""

    replicas = ui.TextInput(
        label="Target Replicas",
        style=discord.TextStyle.short,
        placeholder="e.g., 5",
        required=True,
        max_length=3,
    )

    reason = ui.TextInput(
        label="Reason",
        style=discord.TextStyle.paragraph,
        placeholder="Why are you scaling this service?",
        required=False,
        max_length=500,
    )

    def __init__(self, incident_id: str, direction: str) -> None:
        """Initialize scale modal.

        Args:
            incident_id: Related incident or service
            direction: Scale direction (up/down)
        """
        super().__init__()
        self.incident_id = incident_id
        self.direction = direction

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Handle modal submission."""
        try:
            replicas = int(self.replicas.value)
        except ValueError:
            await interaction.response.send_message(
                "Invalid replica count. Please enter a number.",
                ephemeral=True,
            )
            return

        logger.info(
            "Scale requested via Discord",
            incident_id=self.incident_id,
            replicas=replicas,
            user=interaction.user.name,
        )

        await interaction.response.send_message(
            f"\u2B06\uFE0F Scaling request submitted\n"
            f"Target replicas: {replicas}\n"
            f"Reason: {self.reason.value or 'Not specified'}",
            ephemeral=True,
        )


class ConfirmationView(ui.View):
    """Generic confirmation view for dangerous actions."""

    def __init__(
        self,
        action: str,
        incident_id: str,
        user_id: int,
        data: dict[str, Any] | None = None,
        timeout: float = 60.0,
    ) -> None:
        """Initialize confirmation view.

        Args:
            action: Action being confirmed
            incident_id: Related incident or resource
            user_id: User who initiated (only they can confirm)
            data: Additional data for the action
            timeout: View timeout in seconds
        """
        super().__init__(timeout=timeout)
        self.action = action
        self.incident_id = incident_id
        self.user_id = user_id
        self.data = data or {}
        self.confirmed = False

    @ui.button(
        label="Confirm",
        style=discord.ButtonStyle.danger,
        emoji="\u2705",
    )
    async def confirm(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Confirm the action.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        # Only allow the original user to confirm
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "Only the user who initiated this action can confirm it.",
                ephemeral=True,
            )
            return

        self.confirmed = True
        self.stop()

        logger.info(
            "Action confirmed via Discord",
            action=self.action,
            incident_id=self.incident_id,
            user=interaction.user.name,
        )

        # Execute the confirmed action
        try:
            result = await self._execute_action()
            await interaction.response.send_message(
                f"\u2705 Action `{self.action}` executed successfully!\n{result}",
            )
        except Exception as e:
            await interaction.response.send_message(
                f"Failed to execute action: {e}",
                ephemeral=True,
            )

    @ui.button(
        label="Cancel",
        style=discord.ButtonStyle.secondary,
        emoji="\u274C",
    )
    async def cancel(
        self,
        interaction: discord.Interaction,
        button: ui.Button,
    ) -> None:
        """Cancel the action.

        Args:
            interaction: Discord interaction
            button: The clicked button
        """
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "Only the user who initiated this action can cancel it.",
                ephemeral=True,
            )
            return

        self.stop()

        await interaction.response.send_message(
            f"\u274C Action `{self.action}` cancelled.",
            ephemeral=True,
        )

    async def _execute_action(self) -> str:
        """Execute the confirmed action.

        Returns:
            Result message
        """
        # TODO: Implement actual action execution
        if self.action == "restart_pod":
            return f"Pod restart initiated for incident {self.incident_id}"
        elif self.action == "apply_recommendation":
            return f"Recommendation applied for {self.incident_id}"
        return f"Action {self.action} completed"

    async def on_timeout(self) -> None:
        """Handle view timeout."""
        logger.debug(
            "Confirmation timed out",
            action=self.action,
            incident_id=self.incident_id,
        )
