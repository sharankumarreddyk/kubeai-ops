"""Adaptive Card action handlers for Microsoft Teams bot.

This module handles Action.Execute invocations from Adaptive Cards,
processing user interactions with card buttons and actions.
"""

from typing import Any, Optional, Protocol

import structlog
from botbuilder.core import TurnContext
from botbuilder.schema import InvokeResponse

from .cards import (
    build_incident_card,
    build_status_card,
    build_incidents_list_card,
    build_diagnosis_card,
    build_remediation_card,
    Incident,
    ClusterStatus,
    ServiceStatus,
    DiagnosisResult,
)

logger = structlog.get_logger(__name__)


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

    async def scale_deployment(
        self, incident_id: str, replicas: int
    ) -> Any:
        """Scale a deployment."""
        ...


class ClusterServiceProtocol(Protocol):
    """Protocol for cluster service interface."""

    async def get_status(self) -> Any:
        """Get cluster status."""
        ...


def create_invoke_response(message: str, status: int = 200) -> InvokeResponse:
    """Create an InvokeResponse with a message.

    Args:
        message: Response message
        status: HTTP status code

    Returns:
        InvokeResponse with the message
    """
    return InvokeResponse(
        status=status,
        body={
            "statusCode": status,
            "type": "application/vnd.microsoft.activity.message",
            "value": message,
        },
    )


def create_card_response(card: dict, status: int = 200) -> InvokeResponse:
    """Create an InvokeResponse with an Adaptive Card.

    Args:
        card: Adaptive Card dictionary
        status: HTTP status code

    Returns:
        InvokeResponse with the card
    """
    return InvokeResponse(
        status=status,
        body={
            "statusCode": status,
            "type": "application/vnd.microsoft.card.adaptive",
            "value": card,
        },
    )


async def handle_card_action(
    turn_context: TurnContext,
    incident_service: Optional[IncidentServiceProtocol] = None,
    remediation_service: Optional[RemediationServiceProtocol] = None,
    cluster_service: Optional[ClusterServiceProtocol] = None,
) -> InvokeResponse:
    """Handle Adaptive Card Action.Execute invocations.

    Routes card actions to appropriate handlers based on the verb.

    Args:
        turn_context: Context for the current turn of conversation
        incident_service: Optional incident management service
        remediation_service: Optional remediation execution service
        cluster_service: Optional cluster status service

    Returns:
        InvokeResponse with the result
    """
    action_handler = CardActionHandler(
        incident_service=incident_service,
        remediation_service=remediation_service,
        cluster_service=cluster_service,
    )

    return await action_handler.handle(turn_context)


class CardActionHandler:
    """Handler for Adaptive Card actions.

    Processes Action.Execute invocations and routes to appropriate handlers.
    """

    def __init__(
        self,
        incident_service: Optional[IncidentServiceProtocol] = None,
        remediation_service: Optional[RemediationServiceProtocol] = None,
        cluster_service: Optional[ClusterServiceProtocol] = None,
    ):
        """Initialize the action handler.

        Args:
            incident_service: Optional incident management service
            remediation_service: Optional remediation execution service
            cluster_service: Optional cluster status service
        """
        self.incident_service = incident_service
        self.remediation_service = remediation_service
        self.cluster_service = cluster_service
        self.logger = logger.bind(component="teams_actions")

    async def handle(self, turn_context: TurnContext) -> InvokeResponse:
        """Handle an incoming card action.

        Args:
            turn_context: Context for the current turn of conversation

        Returns:
            InvokeResponse with the result
        """
        try:
            activity = turn_context.activity
            action_value = activity.value or {}

            # Extract action info - Bot Framework format
            action_info = action_value.get("action", {})
            verb = action_info.get("verb") or action_value.get("verb")
            data = action_info.get("data", {}) or action_value.get("data", {})

            # Get user info
            user = activity.from_property.name if activity.from_property else "unknown"

            self.logger.info(
                "Handling card action",
                verb=verb,
                data=data,
                user=user,
            )

            # Route to appropriate handler
            if verb == "acknowledge":
                return await self._handle_acknowledge(data, user)
            elif verb == "restart_pod":
                return await self._handle_restart_pod(data, user)
            elif verb == "escalate":
                return await self._handle_escalate(data, user)
            elif verb == "refresh_status" or verb == "show_status":
                return await self._handle_refresh_status()
            elif verb == "list_incidents":
                return await self._handle_list_incidents()
            elif verb == "view_incident":
                return await self._handle_view_incident(data)
            elif verb == "refresh_diagnosis":
                return await self._handle_refresh_diagnosis(data)
            elif verb == "view_details":
                return await self._handle_view_details(data)
            else:
                self.logger.warning("Unknown action verb", verb=verb)
                return create_invoke_response(
                    f"Unknown action: {verb}", status=200
                )

        except Exception as e:
            self.logger.error("Error handling card action", error=str(e), exc_info=True)
            return create_invoke_response(
                f"Error processing action: {str(e)}", status=200
            )

    async def _handle_acknowledge(
        self, data: dict[str, Any], user: str
    ) -> InvokeResponse:
        """Handle acknowledge action.

        Args:
            data: Action data containing incident_id
            user: User performing the action

        Returns:
            InvokeResponse with result
        """
        incident_id = data.get("incident_id")
        if not incident_id:
            return create_invoke_response("Missing incident ID")

        if self.incident_service:
            try:
                await self.incident_service.acknowledge(incident_id, user)
                self.logger.info(
                    "Incident acknowledged",
                    incident_id=incident_id,
                    user=user,
                )
                return create_invoke_response(
                    f"Incident {incident_id} acknowledged by {user}"
                )
            except Exception as e:
                self.logger.error(
                    "Failed to acknowledge incident",
                    incident_id=incident_id,
                    error=str(e),
                )
                return create_invoke_response(
                    f"Failed to acknowledge: {str(e)}"
                )
        else:
            # Mock response for demo
            return create_invoke_response(
                f"Incident {incident_id} acknowledged by {user}"
            )

    async def _handle_restart_pod(
        self, data: dict[str, Any], user: str
    ) -> InvokeResponse:
        """Handle restart pod action.

        Args:
            data: Action data containing incident_id
            user: User performing the action

        Returns:
            InvokeResponse with result
        """
        incident_id = data.get("incident_id")
        if not incident_id:
            return create_invoke_response("Missing incident ID")

        if self.remediation_service:
            try:
                result = await self.remediation_service.restart_pod(incident_id)
                self.logger.info(
                    "Pod restart initiated",
                    incident_id=incident_id,
                    user=user,
                    result=result,
                )

                # Build remediation result card
                card = build_remediation_card(
                    incident_id=incident_id,
                    action="Pod Restart",
                    success=True,
                    message=f"Pod restart initiated by {user}",
                    details={"result": str(result)} if result else None,
                )
                return create_card_response(card)

            except Exception as e:
                self.logger.error(
                    "Failed to restart pod",
                    incident_id=incident_id,
                    error=str(e),
                )
                card = build_remediation_card(
                    incident_id=incident_id,
                    action="Pod Restart",
                    success=False,
                    message=f"Pod restart failed: {str(e)}",
                )
                return create_card_response(card)
        else:
            # Mock response for demo
            card = build_remediation_card(
                incident_id=incident_id,
                action="Pod Restart",
                success=True,
                message=f"Pod restart initiated by {user}",
                details={"pod": "api-gateway-7d9f8b6c4d-x2k9l", "status": "Terminating"},
            )
            return create_card_response(card)

    async def _handle_escalate(
        self, data: dict[str, Any], user: str
    ) -> InvokeResponse:
        """Handle escalate action.

        Args:
            data: Action data containing incident_id
            user: User performing the action

        Returns:
            InvokeResponse with result
        """
        incident_id = data.get("incident_id")
        if not incident_id:
            return create_invoke_response("Missing incident ID")

        if self.incident_service:
            try:
                await self.incident_service.escalate(incident_id, user)
                self.logger.info(
                    "Incident escalated",
                    incident_id=incident_id,
                    user=user,
                )
                return create_invoke_response(
                    f"Incident {incident_id} escalated by {user}. On-call team notified."
                )
            except Exception as e:
                self.logger.error(
                    "Failed to escalate incident",
                    incident_id=incident_id,
                    error=str(e),
                )
                return create_invoke_response(
                    f"Failed to escalate: {str(e)}"
                )
        else:
            # Mock response for demo
            return create_invoke_response(
                f"Incident {incident_id} escalated by {user}. On-call team notified."
            )

    async def _handle_refresh_status(self) -> InvokeResponse:
        """Handle refresh status action.

        Returns:
            InvokeResponse with updated status card
        """
        if self.cluster_service:
            try:
                status = await self.cluster_service.get_status()
                card = build_status_card(self._convert_cluster_status(status))
                return create_card_response(card)
            except Exception as e:
                self.logger.error("Failed to refresh status", error=str(e))
                return create_invoke_response(f"Failed to refresh status: {str(e)}")
        else:
            # Return mock status
            card = build_status_card(self._get_mock_status())
            return create_card_response(card)

    async def _handle_list_incidents(self) -> InvokeResponse:
        """Handle list incidents action.

        Returns:
            InvokeResponse with incidents list card
        """
        if self.incident_service:
            try:
                raw_incidents = await self.incident_service.list_incidents(limit=10)
                incidents = [self._convert_incident(inc) for inc in raw_incidents]
                card = build_incidents_list_card(incidents)
                return create_card_response(card)
            except Exception as e:
                self.logger.error("Failed to list incidents", error=str(e))
                return create_invoke_response(f"Failed to list incidents: {str(e)}")
        else:
            # Return mock incidents
            card = build_incidents_list_card(self._get_mock_incidents())
            return create_card_response(card)

    async def _handle_view_incident(self, data: dict[str, Any]) -> InvokeResponse:
        """Handle view incident action.

        Args:
            data: Action data containing incident_id

        Returns:
            InvokeResponse with incident card
        """
        incident_id = data.get("incident_id")
        if not incident_id:
            return create_invoke_response("Missing incident ID")

        if self.incident_service:
            try:
                raw_incident = await self.incident_service.get_incident(incident_id)
                incident = self._convert_incident(raw_incident)
                card = build_incident_card(incident)
                return create_card_response(card)
            except Exception as e:
                self.logger.error(
                    "Failed to get incident",
                    incident_id=incident_id,
                    error=str(e),
                )
                return create_invoke_response(f"Failed to get incident: {str(e)}")
        else:
            # Return mock incident
            incident = Incident(
                id=incident_id,
                title=f"Incident {incident_id}",
                severity="medium",
                status="open",
                service="api-gateway",
                description="Mock incident for demonstration",
                alert_count=2,
            )
            card = build_incident_card(incident)
            return create_card_response(card)

    async def _handle_refresh_diagnosis(self, data: dict[str, Any]) -> InvokeResponse:
        """Handle refresh diagnosis action.

        Args:
            data: Action data containing service name

        Returns:
            InvokeResponse with diagnosis card
        """
        service = data.get("service")
        if not service:
            return create_invoke_response("Missing service name")

        # Return mock diagnosis
        diagnosis = self._get_mock_diagnosis(service)
        card = build_diagnosis_card(service, diagnosis)
        return create_card_response(card)

    async def _handle_view_details(self, data: dict[str, Any]) -> InvokeResponse:
        """Handle view details action (same as view incident).

        Args:
            data: Action data containing incident_id

        Returns:
            InvokeResponse with incident card
        """
        return await self._handle_view_incident(data)

    def _convert_cluster_status(self, raw_status: Any) -> ClusterStatus:
        """Convert raw status to ClusterStatus."""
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

        return ClusterStatus()

    def _convert_incident(self, raw_incident: Any) -> Incident:
        """Convert raw incident to Incident."""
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

    def _get_mock_status(self) -> ClusterStatus:
        """Get mock cluster status."""
        return ClusterStatus(
            healthy=True,
            services=[
                ServiceStatus(name="api-gateway", healthy=True, ready_pods=3, total_pods=3),
                ServiceStatus(name="order-service", healthy=True, ready_pods=2, total_pods=2),
                ServiceStatus(name="notification-service", healthy=True, ready_pods=2, total_pods=2),
            ],
            node_count=3,
            pod_count=12,
            namespace_count=5,
        )

    def _get_mock_incidents(self) -> list[Incident]:
        """Get mock incidents."""
        return [
            Incident(
                id="INC-001",
                title="High Memory Usage on api-gateway",
                severity="high",
                status="open",
                service="api-gateway",
                alert_count=3,
            ),
            Incident(
                id="INC-002",
                title="Increased Error Rate on order-service",
                severity="medium",
                status="acknowledged",
                service="order-service",
                alert_count=2,
            ),
        ]

    def _get_mock_diagnosis(self, service: str) -> DiagnosisResult:
        """Get mock diagnosis."""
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
            ],
        )
