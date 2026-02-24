"""Slash command handlers for Slack ChatOps."""

from datetime import datetime, timezone
from typing import Any, TYPE_CHECKING

import structlog

from ..base import AnalysisResult, ChatOpsResult, CommandContext, IncidentNotification
from .formatters import (
    format_diagnosis_result,
    format_error,
    format_help,
    format_incident_details,
    format_incident_list,
    format_runbooks_list,
    format_status_response,
)

if TYPE_CHECKING:
    from ...alert_ingester import AlertIngester
    from ...models import Incident

logger = structlog.get_logger(__name__)


class SlackCommandHandler:
    """Handles slash commands for KubeAI-Ops."""

    def __init__(
        self,
        alert_ingester: "AlertIngester | None" = None,
        ai_engine: Any = None,
    ) -> None:
        """Initialize command handler.

        Args:
            alert_ingester: Alert ingester for incident data
            ai_engine: AI engine for diagnosis
        """
        self.alert_ingester = alert_ingester
        self.ai_engine = ai_engine
        self.logger = logger.bind(component="slack_commands")

    async def handle_command(
        self,
        command: str,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Route and handle a slash command.

        Args:
            command: Command name (status, incidents, diagnose, etc.)
            args: Command arguments
            context: Command execution context

        Returns:
            Result with response blocks
        """
        self.logger.info(
            "Handling command",
            command=command,
            args=args,
            user=context.user_name,
            channel=context.channel_id,
        )

        # Route to appropriate handler
        handlers = {
            "status": self._handle_status,
            "incidents": self._handle_incidents,
            "diagnose": self._handle_diagnose,
            "runbooks": self._handle_runbooks,
            "help": self._handle_help,
        }

        handler = handlers.get(command.lower())
        if not handler:
            return ChatOpsResult.fail(
                "Unknown command",
                error=f"Command '{command}' not recognized. Use `/kubeai help` for available commands.",
            )

        try:
            return await handler(args, context)
        except Exception as e:
            self.logger.error(
                "Command handler error",
                command=command,
                error=str(e),
            )
            return ChatOpsResult(
                success=False,
                message="Command failed",
                error=str(e),
                data={
                    "blocks": format_error(
                        f"Command failed: {e}",
                        "Please try again or contact support if the issue persists.",
                    ),
                },
            )

    async def _handle_status(
        self,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle /kubeai status [namespace] command.

        Args:
            args: Optional namespace argument
            context: Command context

        Returns:
            Status response
        """
        namespace = args[0] if args else None

        # Build status data
        status_data = await self._get_cluster_status(namespace)

        blocks = format_status_response(status_data, namespace)

        return ChatOpsResult.ok(
            "Status retrieved",
            data={"blocks": blocks},
        )

    async def _handle_incidents(
        self,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle /kubeai incidents [id] command.

        Args:
            args: Optional incident ID
            context: Command context

        Returns:
            Incident list or details
        """
        if args:
            # Get specific incident
            incident_id = args[0]
            return await self._get_incident_details(incident_id)
        else:
            # List active incidents
            return await self._list_active_incidents()

    async def _handle_diagnose(
        self,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle /kubeai diagnose <service> command.

        Args:
            args: Service name to diagnose
            context: Command context

        Returns:
            Diagnosis result
        """
        if not args:
            return ChatOpsResult(
                success=False,
                message="Service name required",
                data={
                    "blocks": format_error(
                        "Service name is required",
                        "Usage: `/kubeai diagnose <service-name>`",
                    ),
                },
            )

        service = args[0]
        namespace = args[1] if len(args) > 1 else None

        return await self._run_diagnosis(service, namespace, context)

    async def _handle_runbooks(
        self,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle /kubeai runbooks command.

        Args:
            args: Optional filter arguments
            context: Command context

        Returns:
            Runbooks list
        """
        runbooks = await self._get_runbooks()
        blocks = format_runbooks_list(runbooks)

        return ChatOpsResult.ok(
            "Runbooks retrieved",
            data={"blocks": blocks},
        )

    async def _handle_help(
        self,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle /kubeai help command.

        Args:
            args: Unused
            context: Command context

        Returns:
            Help message
        """
        blocks = format_help()

        return ChatOpsResult.ok(
            "Help displayed",
            data={"blocks": blocks},
        )

    async def _get_cluster_status(
        self,
        namespace: str | None = None,
    ) -> dict[str, Any]:
        """Get cluster status data.

        Args:
            namespace: Optional namespace filter

        Returns:
            Status data dictionary
        """
        # Get open incidents
        open_incidents = []
        active_alerts = 0

        if self.alert_ingester:
            incidents = self.alert_ingester.get_open_incidents()
            if namespace:
                incidents = [
                    i for i in incidents
                    if namespace in i.affected_namespaces
                ]
            open_incidents = incidents
            active_alerts = sum(len(i.alerts) for i in incidents)

        # Get affected services
        affected_services = set()
        for inc in open_incidents:
            affected_services.update(inc.affected_services)

        # Determine overall health
        healthy = len(open_incidents) == 0
        if open_incidents:
            # Check for critical incidents
            critical = any(
                inc.priority.value == "P1"
                for inc in open_incidents
            )
            health_status = "Critical" if critical else "Degraded"
        else:
            health_status = "Healthy"

        # Build recent incidents list
        recent_incidents = []
        for inc in open_incidents[:5]:
            # Determine severity from priority
            severity_map = {"P1": "critical", "P2": "high", "P3": "medium", "P4": "low"}
            severity = severity_map.get(inc.priority.value, "medium")

            recent_incidents.append({
                "id": inc.id,
                "title": inc.title,
                "severity": severity,
                "status": inc.status.value,
            })

        return {
            "healthy": healthy,
            "health_status": health_status,
            "open_incidents": len(open_incidents),
            "active_alerts": active_alerts,
            "affected_services": len(affected_services),
            "recent_incidents": recent_incidents,
            "resources": {
                "cpu_percent": 45.2,  # Placeholder - would come from metrics
                "memory_percent": 62.8,
                "storage_percent": 38.5,
            },
        }

    async def _list_active_incidents(self) -> ChatOpsResult:
        """List all active incidents.

        Returns:
            Incident list response
        """
        if not self.alert_ingester:
            return ChatOpsResult(
                success=False,
                message="Alert ingester not available",
                data={
                    "blocks": format_error(
                        "Unable to retrieve incidents",
                        "The incident system is not currently available.",
                    ),
                },
            )

        incidents = self.alert_ingester.get_open_incidents()

        # Convert to IncidentNotification objects
        notifications = [
            self._incident_to_notification(inc)
            for inc in incidents
        ]

        blocks = format_incident_list(notifications)

        return ChatOpsResult.ok(
            f"Found {len(incidents)} active incidents",
            data={"blocks": blocks},
        )

    async def _get_incident_details(
        self,
        incident_id: str,
    ) -> ChatOpsResult:
        """Get detailed information about an incident.

        Args:
            incident_id: Incident ID

        Returns:
            Incident details response
        """
        if not self.alert_ingester:
            return ChatOpsResult(
                success=False,
                message="Alert ingester not available",
                data={
                    "blocks": format_error(
                        "Unable to retrieve incident",
                        "The incident system is not currently available.",
                    ),
                },
            )

        incident = self.alert_ingester.get_incident(incident_id)
        if not incident:
            return ChatOpsResult(
                success=False,
                message="Incident not found",
                data={
                    "blocks": format_error(
                        f"Incident `{incident_id}` not found",
                        "Use `/kubeai incidents` to list active incidents.",
                    ),
                },
            )

        notification = self._incident_to_notification(incident)

        # Get timeline
        timeline = [
            {
                "timestamp": event.timestamp,
                "description": event.description,
            }
            for event in incident.timeline[-10:]
        ]

        blocks = format_incident_details(notification, timeline)

        return ChatOpsResult.ok(
            f"Retrieved incident {incident_id}",
            data={"blocks": blocks, "incident": notification},
        )

    async def _run_diagnosis(
        self,
        service: str,
        namespace: str | None,
        context: CommandContext,
    ) -> ChatOpsResult:
        """Run AI diagnosis on a service.

        Args:
            service: Service name
            namespace: Optional namespace
            context: Command context

        Returns:
            Diagnosis result
        """
        self.logger.info(
            "Running diagnosis",
            service=service,
            namespace=namespace,
            user=context.user_name,
        )

        # Get related incidents
        related_incidents: list[str] = []
        if self.alert_ingester:
            incidents = self.alert_ingester.get_open_incidents()
            related = [
                i for i in incidents
                if service in i.affected_services
            ]
            related_incidents = [i.id for i in related]

        # Run AI analysis if available
        if self.ai_engine:
            try:
                # Build context for AI analysis
                analysis_context = {
                    "service": service,
                    "namespace": namespace,
                    "related_incidents": related_incidents,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

                # This would call the actual AI engine
                # result = await self.ai_engine.analyze(analysis_context)
                # For now, create a mock result
                analysis = AnalysisResult(
                    summary=f"Diagnosis running for service `{service}`...",
                    root_cause="Analysis in progress",
                    recommendation="Waiting for AI analysis to complete",
                    confidence=0.0,
                    related_incidents=related_incidents,
                )

            except Exception as e:
                self.logger.error("AI diagnosis failed", error=str(e))
                return ChatOpsResult(
                    success=False,
                    message="Diagnosis failed",
                    data={
                        "blocks": format_error(
                            f"AI diagnosis failed: {e}",
                            "Please try again or run manual diagnosis.",
                        ),
                    },
                )
        else:
            # No AI engine available - provide basic diagnosis
            analysis = AnalysisResult(
                summary=f"Basic health check for service `{service}`",
                root_cause=None,
                recommendation="Enable AI engine for detailed diagnosis",
                confidence=0.5,
                evidence=[
                    f"Service: {service}",
                    f"Namespace: {namespace or 'default'}",
                    f"Related incidents: {len(related_incidents)}",
                ],
                related_incidents=related_incidents,
            )

        blocks = format_diagnosis_result(service, analysis)

        return ChatOpsResult.ok(
            f"Diagnosis complete for {service}",
            data={"blocks": blocks, "analysis": analysis},
        )

    async def _get_runbooks(self) -> list[dict[str, Any]]:
        """Get available runbooks.

        Returns:
            List of runbook data
        """
        # This would typically fetch from a runbook repository
        return [
            {
                "name": "High CPU Usage",
                "description": "Steps to diagnose and resolve high CPU utilization",
                "url": "https://runbooks.example.com/high-cpu",
            },
            {
                "name": "Memory Leak Investigation",
                "description": "How to identify and fix memory leaks in services",
                "url": "https://runbooks.example.com/memory-leak",
            },
            {
                "name": "Pod CrashLoopBackOff",
                "description": "Troubleshooting pods stuck in CrashLoopBackOff",
                "url": "https://runbooks.example.com/crashloop",
            },
            {
                "name": "Database Connection Issues",
                "description": "Resolving database connectivity problems",
                "url": "https://runbooks.example.com/db-connection",
            },
            {
                "name": "Service Unavailable (503)",
                "description": "Investigating and fixing 503 errors",
                "url": "https://runbooks.example.com/503-errors",
            },
        ]

    def _incident_to_notification(
        self,
        incident: "Incident",
    ) -> IncidentNotification:
        """Convert an Incident model to IncidentNotification.

        Args:
            incident: Incident model

        Returns:
            IncidentNotification object
        """
        # Determine severity from priority
        severity_map = {"P1": "critical", "P2": "high", "P3": "medium", "P4": "low"}
        severity = severity_map.get(incident.priority.value, "medium")

        # Get primary service and namespace
        service = next(iter(incident.affected_services), None)
        namespace = next(iter(incident.affected_namespaces), None)

        return IncidentNotification(
            id=incident.id,
            title=incident.title,
            severity=severity,
            status=incident.status.value,
            service=service,
            namespace=namespace,
            description=incident.description,
            alert_count=len(incident.alerts),
            created_at=incident.created_at,
            root_cause=incident.root_cause,
            recommended_action=incident.remediation_action,
            affected_services=list(incident.affected_services),
            labels={},
        )
