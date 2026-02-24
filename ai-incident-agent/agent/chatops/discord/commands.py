"""Discord slash commands for KubeAI-Ops incident management."""

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

import structlog

from .formatters import (
    format_status_embed,
    format_incident_embed,
    format_incident_list_embed,
    format_diagnosis_embed,
    format_runbook_embed,
    format_runbook_list_embed,
    format_help_embed,
    truncate_text,
)
from .views import IncidentActionsView, DiagnosisActionsView

if TYPE_CHECKING:
    from .bot import KubeAIBot

logger = structlog.get_logger(__name__)


# Maximum embed description length
MAX_EMBED_DESC = 4096


class StatusCommands(commands.Cog):
    """Slash commands for cluster status and health checks."""

    def __init__(self, bot: "KubeAIBot") -> None:
        self.bot = bot

    @app_commands.command(
        name="status",
        description="Show cluster health status",
    )
    @app_commands.describe(
        namespace="Optional namespace to check (leave empty for cluster-wide status)"
    )
    async def status(
        self,
        interaction: discord.Interaction,
        namespace: str | None = None,
    ) -> None:
        """Show cluster or namespace health status.

        Args:
            interaction: Discord interaction
            namespace: Optional namespace filter
        """
        await interaction.response.defer()

        logger.info(
            "Status command invoked",
            user=interaction.user.name,
            namespace=namespace,
        )

        try:
            # Get cluster status from backend
            status_data = await self._get_cluster_status(namespace)
            embed = format_status_embed(status_data, namespace)

            await interaction.followup.send(embed=embed)

        except Exception as e:
            logger.error("Status command failed", error=str(e))
            await interaction.followup.send(
                f"Failed to get cluster status: {e}",
                ephemeral=True,
            )

    async def _get_cluster_status(self, namespace: str | None = None) -> dict:
        """Fetch cluster status from backend services.

        Args:
            namespace: Optional namespace filter

        Returns:
            Status data dictionary
        """
        # TODO: Integrate with actual Kubernetes/Prometheus clients
        # This is a placeholder implementation
        return {
            "healthy": True,
            "namespace": namespace,
            "services": [
                {
                    "name": "api-gateway",
                    "healthy": True,
                    "degraded": False,
                    "ready_pods": 3,
                    "total_pods": 3,
                },
                {
                    "name": "order-service",
                    "healthy": True,
                    "degraded": False,
                    "ready_pods": 2,
                    "total_pods": 2,
                },
                {
                    "name": "notification-service",
                    "healthy": False,
                    "degraded": True,
                    "ready_pods": 1,
                    "total_pods": 2,
                },
            ],
            "node_count": 5,
            "pod_count": 42,
            "alert_count": 2,
        }

    @app_commands.command(
        name="help",
        description="Show KubeAI-Ops bot help and available commands",
    )
    async def help_command(self, interaction: discord.Interaction) -> None:
        """Display help information about available commands."""
        await interaction.response.defer(ephemeral=True)

        embed = format_help_embed()
        await interaction.followup.send(embed=embed, ephemeral=True)


class IncidentCommands(commands.Cog):
    """Slash commands for incident management."""

    def __init__(self, bot: "KubeAIBot") -> None:
        self.bot = bot

    @app_commands.command(
        name="incidents",
        description="List active incidents",
    )
    @app_commands.describe(
        status="Filter by status (open, investigating, mitigating, resolved)",
        limit="Maximum number of incidents to show (default: 10)",
    )
    @app_commands.choices(
        status=[
            app_commands.Choice(name="Open", value="open"),
            app_commands.Choice(name="Investigating", value="investigating"),
            app_commands.Choice(name="Mitigating", value="mitigating"),
            app_commands.Choice(name="Resolved", value="resolved"),
            app_commands.Choice(name="All", value="all"),
        ]
    )
    async def incidents(
        self,
        interaction: discord.Interaction,
        status: str = "open",
        limit: int = 10,
    ) -> None:
        """List incidents with optional filters.

        Args:
            interaction: Discord interaction
            status: Status filter
            limit: Maximum incidents to return
        """
        await interaction.response.defer()

        logger.info(
            "Incidents command invoked",
            user=interaction.user.name,
            status=status,
            limit=limit,
        )

        try:
            # Get incidents from backend
            incidents = await self._get_incidents(
                status=None if status == "all" else status,
                limit=min(limit, 25),  # Cap at 25 for embed limits
            )

            if not incidents:
                await interaction.followup.send(
                    f"No incidents found with status: {status}",
                    ephemeral=True,
                )
                return

            embed = format_incident_list_embed(incidents, status)
            await interaction.followup.send(embed=embed)

        except Exception as e:
            logger.error("Incidents command failed", error=str(e))
            await interaction.followup.send(
                f"Failed to fetch incidents: {e}",
                ephemeral=True,
            )

    @app_commands.command(
        name="incident",
        description="Show detailed information about a specific incident",
    )
    @app_commands.describe(
        incident_id="Incident ID (e.g., inc-a1b2c3d4)"
    )
    async def incident_detail(
        self,
        interaction: discord.Interaction,
        incident_id: str,
    ) -> None:
        """Show detailed incident information with action buttons.

        Args:
            interaction: Discord interaction
            incident_id: Incident identifier
        """
        await interaction.response.defer()

        logger.info(
            "Incident detail command invoked",
            user=interaction.user.name,
            incident_id=incident_id,
        )

        try:
            # Get incident details
            incident = await self._get_incident(incident_id)

            if not incident:
                await interaction.followup.send(
                    f"Incident `{incident_id}` not found",
                    ephemeral=True,
                )
                return

            # Get AI analysis if available
            analysis = incident.get("analysis")

            embed = format_incident_embed(incident, analysis)
            view = IncidentActionsView(incident_id, self.bot)

            await interaction.followup.send(embed=embed, view=view)

        except Exception as e:
            logger.error(
                "Incident detail command failed",
                incident_id=incident_id,
                error=str(e),
            )
            await interaction.followup.send(
                f"Failed to fetch incident: {e}",
                ephemeral=True,
            )

    async def _get_incidents(
        self,
        status: str | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """Fetch incidents from backend.

        Args:
            status: Optional status filter
            limit: Maximum incidents to return

        Returns:
            List of incident dictionaries
        """
        # TODO: Integrate with actual incident service
        # This is a placeholder implementation
        return [
            {
                "id": "inc-a1b2c3d4",
                "title": "High CPU usage on order-service",
                "severity": "high",
                "status": "investigating",
                "service": "order-service",
                "namespace": "production",
                "alert_count": 3,
                "created_at": "2024-01-15T10:30:00Z",
            },
            {
                "id": "inc-e5f6g7h8",
                "title": "Memory pressure on notification-service",
                "severity": "medium",
                "status": "open",
                "service": "notification-service",
                "namespace": "production",
                "alert_count": 1,
                "created_at": "2024-01-15T11:00:00Z",
            },
        ]

    async def _get_incident(self, incident_id: str) -> dict | None:
        """Fetch a single incident by ID.

        Args:
            incident_id: Incident identifier

        Returns:
            Incident dictionary or None if not found
        """
        # TODO: Integrate with actual incident service
        # This is a placeholder implementation
        if incident_id == "inc-a1b2c3d4":
            return {
                "id": "inc-a1b2c3d4",
                "title": "High CPU usage on order-service",
                "description": "CPU utilization exceeded 90% threshold for more than 5 minutes",
                "severity": "high",
                "status": "investigating",
                "service": "order-service",
                "namespace": "production",
                "alert_count": 3,
                "created_at": "2024-01-15T10:30:00Z",
                "affected_services": ["order-service", "api-gateway"],
                "analysis": {
                    "summary": "High CPU caused by inefficient database query in order processing",
                    "recommendation": "Consider adding index on orders.created_at column",
                    "confidence": 0.85,
                },
            }
        return None


class DiagnoseCommands(commands.Cog):
    """Slash commands for AI-powered diagnosis."""

    def __init__(self, bot: "KubeAIBot") -> None:
        self.bot = bot

    @app_commands.command(
        name="diagnose",
        description="Run AI diagnosis on a service",
    )
    @app_commands.describe(
        service="Service name to diagnose",
        namespace="Namespace (default: production)",
        time_range="Time range to analyze (default: 15m)",
    )
    @app_commands.choices(
        time_range=[
            app_commands.Choice(name="Last 5 minutes", value="5m"),
            app_commands.Choice(name="Last 15 minutes", value="15m"),
            app_commands.Choice(name="Last 30 minutes", value="30m"),
            app_commands.Choice(name="Last 1 hour", value="1h"),
            app_commands.Choice(name="Last 6 hours", value="6h"),
        ]
    )
    async def diagnose(
        self,
        interaction: discord.Interaction,
        service: str,
        namespace: str = "production",
        time_range: str = "15m",
    ) -> None:
        """Run AI diagnosis on a service.

        Args:
            interaction: Discord interaction
            service: Service name to diagnose
            namespace: Kubernetes namespace
            time_range: Time range for analysis
        """
        await interaction.response.defer()

        logger.info(
            "Diagnose command invoked",
            user=interaction.user.name,
            service=service,
            namespace=namespace,
            time_range=time_range,
        )

        # Send initial "analyzing" message
        analyzing_embed = discord.Embed(
            title=f"Analyzing {service}...",
            description=(
                f"Running AI diagnosis on `{service}` in namespace `{namespace}`\n"
                f"Time range: {time_range}"
            ),
            color=discord.Color.blue(),
        )
        analyzing_embed.set_footer(text="This may take a few moments...")

        await interaction.followup.send(embed=analyzing_embed)

        try:
            # Run AI diagnosis
            analysis = await self._run_diagnosis(service, namespace, time_range)

            # Create diagnosis embed
            embed = format_diagnosis_embed(service, analysis)
            view = DiagnosisActionsView(service, analysis, self.bot)

            # Edit the original message with results
            await interaction.edit_original_response(embed=embed, view=view)

        except Exception as e:
            logger.error(
                "Diagnose command failed",
                service=service,
                error=str(e),
            )
            error_embed = discord.Embed(
                title=f"Diagnosis Failed",
                description=f"Failed to diagnose `{service}`: {e}",
                color=discord.Color.red(),
            )
            await interaction.edit_original_response(embed=error_embed, view=None)

    async def _run_diagnosis(
        self,
        service: str,
        namespace: str,
        time_range: str,
    ) -> dict:
        """Run AI diagnosis on a service.

        Args:
            service: Service name
            namespace: Kubernetes namespace
            time_range: Time range for analysis

        Returns:
            Analysis result dictionary
        """
        # TODO: Integrate with actual AI engine
        # This is a placeholder implementation
        import asyncio

        await asyncio.sleep(2)  # Simulate analysis time

        return {
            "summary": (
                f"Analysis of {service} shows elevated error rates in the last {time_range}. "
                "The service appears to be experiencing intermittent connection timeouts "
                "to the downstream database service."
            ),
            "root_cause": (
                "Database connection pool exhaustion due to slow queries "
                "not releasing connections properly."
            ),
            "recommendation": (
                "1. Increase connection pool size from 10 to 25\n"
                "2. Add query timeout of 30s for long-running queries\n"
                "3. Consider adding connection pool monitoring"
            ),
            "confidence": 0.78,
            "evidence": [
                "Error rate increased 300% in last 15 minutes",
                "Database connection wait time: 5.2s average",
                "OOM kills: 0, Pod restarts: 2",
            ],
            "metrics": {
                "error_rate": "12.5%",
                "latency_p99": "2.3s",
                "cpu_usage": "45%",
                "memory_usage": "78%",
            },
            "related_services": ["database", "cache-service"],
        }

    @app_commands.command(
        name="runbooks",
        description="List available runbooks",
    )
    @app_commands.describe(
        category="Filter by category (optional)",
    )
    @app_commands.choices(
        category=[
            app_commands.Choice(name="All", value="all"),
            app_commands.Choice(name="Database", value="database"),
            app_commands.Choice(name="Kubernetes", value="kubernetes"),
            app_commands.Choice(name="Network", value="network"),
            app_commands.Choice(name="Performance", value="performance"),
        ]
    )
    async def runbooks(
        self,
        interaction: discord.Interaction,
        category: str = "all",
    ) -> None:
        """List available runbooks.

        Args:
            interaction: Discord interaction
            category: Category filter
        """
        await interaction.response.defer()

        logger.info(
            "Runbooks command invoked",
            user=interaction.user.name,
            category=category,
        )

        try:
            runbooks = await self._get_runbooks(
                category=None if category == "all" else category
            )

            if not runbooks:
                await interaction.followup.send(
                    f"No runbooks found in category: {category}",
                    ephemeral=True,
                )
                return

            embed = format_runbook_list_embed(runbooks, category)
            await interaction.followup.send(embed=embed)

        except Exception as e:
            logger.error("Runbooks command failed", error=str(e))
            await interaction.followup.send(
                f"Failed to fetch runbooks: {e}",
                ephemeral=True,
            )

    @app_commands.command(
        name="runbook",
        description="Show a specific runbook",
    )
    @app_commands.describe(
        name="Runbook name",
    )
    async def runbook_detail(
        self,
        interaction: discord.Interaction,
        name: str,
    ) -> None:
        """Show detailed runbook information.

        Args:
            interaction: Discord interaction
            name: Runbook name
        """
        await interaction.response.defer()

        try:
            runbook = await self._get_runbook(name)

            if not runbook:
                await interaction.followup.send(
                    f"Runbook `{name}` not found",
                    ephemeral=True,
                )
                return

            embed = format_runbook_embed(runbook)
            await interaction.followup.send(embed=embed)

        except Exception as e:
            logger.error("Runbook detail command failed", error=str(e))
            await interaction.followup.send(
                f"Failed to fetch runbook: {e}",
                ephemeral=True,
            )

    async def _get_runbooks(self, category: str | None = None) -> list[dict]:
        """Fetch available runbooks.

        Args:
            category: Optional category filter

        Returns:
            List of runbook dictionaries
        """
        # TODO: Integrate with actual runbook service
        runbooks = [
            {
                "name": "pod-restart",
                "title": "Pod Restart Procedure",
                "category": "kubernetes",
                "description": "Steps to safely restart a pod",
            },
            {
                "name": "db-connection-pool",
                "title": "Database Connection Pool Tuning",
                "category": "database",
                "description": "How to tune connection pool settings",
            },
            {
                "name": "high-cpu-investigation",
                "title": "High CPU Investigation",
                "category": "performance",
                "description": "Steps to investigate high CPU usage",
            },
            {
                "name": "network-troubleshooting",
                "title": "Network Troubleshooting",
                "category": "network",
                "description": "Common network issues and solutions",
            },
        ]

        if category:
            return [r for r in runbooks if r["category"] == category]
        return runbooks

    async def _get_runbook(self, name: str) -> dict | None:
        """Fetch a specific runbook.

        Args:
            name: Runbook name

        Returns:
            Runbook dictionary or None
        """
        # TODO: Integrate with actual runbook service
        runbooks = {
            "pod-restart": {
                "name": "pod-restart",
                "title": "Pod Restart Procedure",
                "category": "kubernetes",
                "description": "Steps to safely restart a pod in Kubernetes",
                "steps": [
                    "Identify the pod: `kubectl get pods -n <namespace>`",
                    "Check pod logs: `kubectl logs <pod-name> -n <namespace>`",
                    "Delete the pod: `kubectl delete pod <pod-name> -n <namespace>`",
                    "Verify new pod is running: `kubectl get pods -n <namespace>`",
                ],
                "prerequisites": [
                    "kubectl access configured",
                    "Appropriate RBAC permissions",
                ],
                "warnings": [
                    "Ensure service has multiple replicas before restarting",
                    "Check for any in-flight requests",
                ],
            },
        }
        return runbooks.get(name)
