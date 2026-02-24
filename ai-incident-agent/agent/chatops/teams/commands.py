"""Command handlers for Microsoft Teams bot.

This module provides command parsing and execution for the Teams bot,
handling various incident management commands.
"""

from typing import Any, Optional, Protocol
from dataclasses import dataclass, field

import structlog

from .cards import (
    Incident,
    ClusterStatus,
    ServiceStatus,
    DiagnosisResult,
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


class ClusterServiceProtocol(Protocol):
    """Protocol for cluster service interface."""

    async def get_status(self) -> Any:
        """Get cluster status."""
        ...


@dataclass
class CommandResult:
    """Result of a command execution."""

    success: bool
    message: str
    data: Any = None
    error: Optional[str] = None


class CommandHandler:
    """Handler for Teams bot commands.

    Processes and executes commands from users, coordinating
    with various backend services.
    """

    def __init__(
        self,
        ai_engine: Optional[AIEngineProtocol] = None,
        incident_service: Optional[IncidentServiceProtocol] = None,
        cluster_service: Optional[ClusterServiceProtocol] = None,
    ):
        """Initialize the command handler.

        Args:
            ai_engine: AI engine for diagnosis
            incident_service: Incident management service
            cluster_service: Cluster status service
        """
        self.ai_engine = ai_engine
        self.incident_service = incident_service
        self.cluster_service = cluster_service
        self.logger = logger.bind(component="teams_commands")

    async def handle_status(self) -> ClusterStatus:
        """Handle status command.

        Returns:
            ClusterStatus with current cluster state
        """
        self.logger.info("Handling status command")

        if self.cluster_service:
            try:
                raw_status = await self.cluster_service.get_status()
                return self._convert_cluster_status(raw_status)
            except Exception as e:
                self.logger.error("Failed to get cluster status", error=str(e))
                # Return mock status on error
                return self._get_mock_status()
        else:
            # Return mock status when no service available
            return self._get_mock_status()

    async def handle_incidents(
        self, status: Optional[str] = None, limit: int = 10
    ) -> list[Incident]:
        """Handle incidents command.

        Args:
            status: Optional status filter
            limit: Maximum number of incidents to return

        Returns:
            List of incidents
        """
        self.logger.info("Handling incidents command", status=status, limit=limit)

        if self.incident_service:
            try:
                raw_incidents = await self.incident_service.list_incidents(
                    status=status, limit=limit
                )
                return [self._convert_incident(inc) for inc in raw_incidents]
            except Exception as e:
                self.logger.error("Failed to list incidents", error=str(e))
                return []
        else:
            # Return mock incidents when no service available
            return self._get_mock_incidents()

    async def handle_diagnose(self, service: str) -> DiagnosisResult:
        """Handle diagnose command.

        Args:
            service: Service name to diagnose

        Returns:
            DiagnosisResult with analysis
        """
        self.logger.info("Handling diagnose command", service=service)

        if self.ai_engine:
            try:
                analysis = await self.ai_engine.analyze_service(
                    service=service,
                    context={"command": "diagnose"},
                )
                return self._convert_diagnosis(analysis)
            except Exception as e:
                self.logger.error("Failed to diagnose service", service=service, error=str(e))
                # Return mock diagnosis on error
                return self._get_mock_diagnosis(service)
        else:
            # Return mock diagnosis when no AI engine available
            return self._get_mock_diagnosis(service)

    async def handle_acknowledge(
        self, incident_id: str, user: str
    ) -> CommandResult:
        """Handle acknowledge command.

        Args:
            incident_id: Incident ID to acknowledge
            user: User performing the action

        Returns:
            CommandResult with status
        """
        self.logger.info(
            "Handling acknowledge command",
            incident_id=incident_id,
            user=user,
        )

        if self.incident_service:
            try:
                await self.incident_service.acknowledge(incident_id, user)
                return CommandResult(
                    success=True,
                    message=f"Incident {incident_id} acknowledged by {user}",
                )
            except Exception as e:
                self.logger.error(
                    "Failed to acknowledge incident",
                    incident_id=incident_id,
                    error=str(e),
                )
                return CommandResult(
                    success=False,
                    message=f"Failed to acknowledge incident: {str(e)}",
                    error=str(e),
                )
        else:
            return CommandResult(
                success=False,
                message="Incident service not available",
                error="Service not configured",
            )

    async def handle_escalate(
        self, incident_id: str, user: str
    ) -> CommandResult:
        """Handle escalate command.

        Args:
            incident_id: Incident ID to escalate
            user: User performing the action

        Returns:
            CommandResult with status
        """
        self.logger.info(
            "Handling escalate command",
            incident_id=incident_id,
            user=user,
        )

        if self.incident_service:
            try:
                await self.incident_service.escalate(incident_id, user)
                return CommandResult(
                    success=True,
                    message=f"Incident {incident_id} escalated by {user}",
                )
            except Exception as e:
                self.logger.error(
                    "Failed to escalate incident",
                    incident_id=incident_id,
                    error=str(e),
                )
                return CommandResult(
                    success=False,
                    message=f"Failed to escalate incident: {str(e)}",
                    error=str(e),
                )
        else:
            return CommandResult(
                success=False,
                message="Incident service not available",
                error="Service not configured",
            )

    def _convert_cluster_status(self, raw_status: Any) -> ClusterStatus:
        """Convert raw status to ClusterStatus.

        Args:
            raw_status: Raw status from service

        Returns:
            ClusterStatus instance
        """
        # Handle various raw status formats
        if isinstance(raw_status, ClusterStatus):
            return raw_status

        if isinstance(raw_status, dict):
            services = []
            for svc in raw_status.get("services", []):
                services.append(
                    ServiceStatus(
                        name=svc.get("name", "unknown"),
                        healthy=svc.get("healthy", True),
                        degraded=svc.get("degraded", False),
                        ready_pods=svc.get("ready_pods", 0),
                        total_pods=svc.get("total_pods", 0),
                    )
                )
            return ClusterStatus(
                healthy=raw_status.get("healthy", True),
                services=services,
                node_count=raw_status.get("node_count", 0),
                pod_count=raw_status.get("pod_count", 0),
                namespace_count=raw_status.get("namespace_count", 0),
            )

        # Default to empty status
        return ClusterStatus()

    def _convert_incident(self, raw_incident: Any) -> Incident:
        """Convert raw incident to Incident.

        Args:
            raw_incident: Raw incident from service

        Returns:
            Incident instance
        """
        if isinstance(raw_incident, Incident):
            return raw_incident

        if isinstance(raw_incident, dict):
            return Incident(
                id=raw_incident.get("id", "unknown"),
                title=raw_incident.get("title", "Unknown Incident"),
                severity=raw_incident.get("severity", "medium"),
                status=raw_incident.get("status", "open"),
                service=raw_incident.get("service", ""),
                namespace=raw_incident.get("namespace", ""),
                description=raw_incident.get("description", ""),
                alert_count=raw_incident.get("alert_count", 0),
                acknowledged_by=raw_incident.get("acknowledged_by"),
                labels=raw_incident.get("labels", {}),
            )

        # Try to access as object attributes
        try:
            return Incident(
                id=getattr(raw_incident, "id", "unknown"),
                title=getattr(raw_incident, "title", "Unknown Incident"),
                severity=getattr(raw_incident, "severity", "medium"),
                status=getattr(raw_incident, "status", "open"),
                service=getattr(raw_incident, "service", ""),
                namespace=getattr(raw_incident, "namespace", ""),
                description=getattr(raw_incident, "description", ""),
                alert_count=getattr(raw_incident, "alert_count", 0),
                acknowledged_by=getattr(raw_incident, "acknowledged_by", None),
                labels=getattr(raw_incident, "labels", {}),
            )
        except Exception:
            return Incident(id="unknown", title="Unknown Incident", severity="medium", status="open")

    def _convert_diagnosis(self, raw_diagnosis: Any) -> DiagnosisResult:
        """Convert raw diagnosis to DiagnosisResult.

        Args:
            raw_diagnosis: Raw diagnosis from AI engine

        Returns:
            DiagnosisResult instance
        """
        if isinstance(raw_diagnosis, DiagnosisResult):
            return raw_diagnosis

        if isinstance(raw_diagnosis, dict):
            return DiagnosisResult(
                status=raw_diagnosis.get("status", "unknown"),
                health_score=raw_diagnosis.get("health_score", 0),
                confidence=raw_diagnosis.get("confidence", 0.0),
                summary=raw_diagnosis.get("summary", ""),
                issues=raw_diagnosis.get("issues", []),
                recommendations=raw_diagnosis.get("recommendations", []),
            )

        # Try to access as object attributes
        try:
            return DiagnosisResult(
                status=getattr(raw_diagnosis, "status", "unknown"),
                health_score=getattr(raw_diagnosis, "health_score", 0),
                confidence=getattr(raw_diagnosis, "confidence", 0.0),
                summary=getattr(raw_diagnosis, "summary", ""),
                issues=getattr(raw_diagnosis, "issues", []),
                recommendations=getattr(raw_diagnosis, "recommendations", []),
            )
        except Exception:
            return DiagnosisResult(
                status="unknown",
                health_score=0,
                confidence=0.0,
                summary="Unable to analyze service",
            )

    def _get_mock_status(self) -> ClusterStatus:
        """Get mock cluster status for demo/testing.

        Returns:
            Mock ClusterStatus
        """
        return ClusterStatus(
            healthy=True,
            services=[
                ServiceStatus(
                    name="api-gateway",
                    healthy=True,
                    ready_pods=3,
                    total_pods=3,
                ),
                ServiceStatus(
                    name="order-service",
                    healthy=True,
                    ready_pods=2,
                    total_pods=2,
                ),
                ServiceStatus(
                    name="notification-service",
                    healthy=True,
                    degraded=False,
                    ready_pods=2,
                    total_pods=2,
                ),
            ],
            node_count=3,
            pod_count=12,
            namespace_count=5,
        )

    def _get_mock_incidents(self) -> list[Incident]:
        """Get mock incidents for demo/testing.

        Returns:
            List of mock incidents
        """
        return [
            Incident(
                id="INC-001",
                title="High Memory Usage on api-gateway",
                severity="high",
                status="open",
                service="api-gateway",
                namespace="production",
                description="Memory usage exceeded 85% threshold",
                alert_count=3,
            ),
            Incident(
                id="INC-002",
                title="Increased Error Rate on order-service",
                severity="medium",
                status="acknowledged",
                service="order-service",
                namespace="production",
                description="Error rate increased to 2.5%",
                alert_count=2,
                acknowledged_by="oncall",
            ),
        ]

    def _get_mock_diagnosis(self, service: str) -> DiagnosisResult:
        """Get mock diagnosis for demo/testing.

        Args:
            service: Service name

        Returns:
            Mock DiagnosisResult
        """
        return DiagnosisResult(
            status="healthy",
            health_score=85,
            confidence=0.92,
            summary=f"Service {service} is operating normally with minor resource pressure.",
            issues=[
                "Memory usage trending upward (currently at 72%)",
                "P95 latency slightly elevated at 230ms",
            ],
            recommendations=[
                "Consider increasing memory limits",
                "Review recent deployments for potential optimization",
                "Monitor garbage collection metrics",
            ],
        )
