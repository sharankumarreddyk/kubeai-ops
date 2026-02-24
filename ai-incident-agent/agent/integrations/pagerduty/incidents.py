"""PagerDuty incident management for bidirectional sync.

This module provides functionality to create, update, and resolve PagerDuty
incidents, with proper severity mapping between KubeAI-Ops and PagerDuty.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, TYPE_CHECKING

import structlog
from pydantic import BaseModel, Field

from .client import (
    EventAction,
    EventResponse,
    EventSeverity,
    PagerDutyAPIError,
    PagerDutyClient,
)

if TYPE_CHECKING:
    from ...models.incident import Incident, IncidentPriority, IncidentStatus

logger = structlog.get_logger(__name__)


class PDIncidentStatus(str, Enum):
    """PagerDuty incident status values."""

    TRIGGERED = "triggered"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class PDIncidentUrgency(str, Enum):
    """PagerDuty incident urgency levels."""

    HIGH = "high"
    LOW = "low"


class PDIncident(BaseModel):
    """PagerDuty incident data model."""

    id: str = Field(description="PagerDuty incident ID")
    incident_number: int = Field(description="Human-readable incident number")
    title: str = Field(description="Incident title")
    description: str | None = Field(default=None, description="Incident description")
    status: PDIncidentStatus = Field(description="Current incident status")
    urgency: PDIncidentUrgency = Field(description="Incident urgency")
    created_at: datetime = Field(description="When the incident was created")
    last_status_change_at: datetime | None = Field(
        default=None,
        description="When the status last changed",
    )
    html_url: str = Field(description="URL to the incident in PagerDuty")
    service_id: str | None = Field(default=None, description="Associated service ID")
    service_name: str | None = Field(default=None, description="Associated service name")
    escalation_policy_id: str | None = Field(
        default=None,
        description="Associated escalation policy ID",
    )
    assignments: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Current assignments",
    )
    acknowledgements: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Acknowledgements",
    )
    alert_counts: dict[str, int] = Field(
        default_factory=dict,
        description="Alert counts by status",
    )
    dedup_key: str | None = Field(
        default=None,
        description="Deduplication key for event correlation",
    )

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "PDIncident":
        """Create a PDIncident from PagerDuty API response.

        Args:
            data: Incident data from PagerDuty API

        Returns:
            PDIncident instance
        """
        service = data.get("service", {})
        escalation_policy = data.get("escalation_policy", {})

        # Parse timestamps
        created_at = datetime.fromisoformat(
            data["created_at"].replace("Z", "+00:00")
        )
        last_status_change_at = None
        if data.get("last_status_change_at"):
            last_status_change_at = datetime.fromisoformat(
                data["last_status_change_at"].replace("Z", "+00:00")
            )

        return cls(
            id=data["id"],
            incident_number=data.get("incident_number", 0),
            title=data.get("title", ""),
            description=data.get("description"),
            status=PDIncidentStatus(data.get("status", "triggered")),
            urgency=PDIncidentUrgency(data.get("urgency", "high")),
            created_at=created_at,
            last_status_change_at=last_status_change_at,
            html_url=data.get("html_url", ""),
            service_id=service.get("id"),
            service_name=service.get("summary"),
            escalation_policy_id=escalation_policy.get("id"),
            assignments=data.get("assignments", []),
            acknowledgements=data.get("acknowledgements", []),
            alert_counts=data.get("alert_counts", {}),
        )


class IncidentSyncResult(BaseModel):
    """Result of an incident sync operation."""

    success: bool = Field(description="Whether the operation succeeded")
    pagerduty_incident_id: str | None = Field(
        default=None,
        description="PagerDuty incident ID",
    )
    dedup_key: str | None = Field(default=None, description="Deduplication key")
    message: str = Field(description="Result message")
    error: str | None = Field(default=None, description="Error message if failed")
    pagerduty_url: str | None = Field(
        default=None,
        description="URL to incident in PagerDuty",
    )


# Severity mapping from KubeAI-Ops priority to PagerDuty severity
PRIORITY_TO_SEVERITY: dict[str, EventSeverity] = {
    "P1": EventSeverity.CRITICAL,
    "P2": EventSeverity.ERROR,
    "P3": EventSeverity.WARNING,
    "P4": EventSeverity.INFO,
}

# Status mapping from KubeAI-Ops to PagerDuty
STATUS_TO_ACTION: dict[str, EventAction] = {
    "open": EventAction.TRIGGER,
    "investigating": EventAction.ACKNOWLEDGE,
    "mitigating": EventAction.ACKNOWLEDGE,
    "resolved": EventAction.RESOLVE,
}


class PagerDutyIncidentManager:
    """Manager for PagerDuty incident operations.

    This class provides methods to create, update, and resolve PagerDuty
    incidents, maintaining bidirectional sync with KubeAI-Ops incidents.

    Example:
        ```python
        manager = PagerDutyIncidentManager(client)

        # Create incident from KubeAI-Ops incident
        result = await manager.create_incident(kubeai_incident)

        # Sync status change
        result = await manager.sync_status(
            incident_id="inc-abc123",
            new_status=IncidentStatus.INVESTIGATING,
        )
        ```
    """

    def __init__(
        self,
        client: PagerDutyClient,
        default_service_id: str | None = None,
    ) -> None:
        """Initialize the incident manager.

        Args:
            client: PagerDuty API client
            default_service_id: Default service ID for incidents
        """
        self.client = client
        self.default_service_id = default_service_id
        self.logger = logger.bind(component="pd_incident_manager")

        # Track dedup keys for incidents
        self._dedup_keys: dict[str, str] = {}

    def _generate_dedup_key(self, incident_id: str) -> str:
        """Generate a deduplication key for an incident.

        Args:
            incident_id: KubeAI-Ops incident ID

        Returns:
            Deduplication key for PagerDuty
        """
        return f"kubeai-incident-{incident_id}"

    def _map_priority_to_severity(self, priority: str) -> EventSeverity:
        """Map KubeAI-Ops priority to PagerDuty severity.

        Args:
            priority: KubeAI-Ops incident priority (P1, P2, P3, P4)

        Returns:
            PagerDuty event severity
        """
        return PRIORITY_TO_SEVERITY.get(priority, EventSeverity.WARNING)

    def _build_custom_details(self, incident: Any) -> dict[str, Any]:
        """Build custom details for PagerDuty event.

        Args:
            incident: KubeAI-Ops incident object

        Returns:
            Dictionary of custom details
        """
        details: dict[str, Any] = {
            "incident_id": incident.id,
            "priority": incident.priority.value if hasattr(incident.priority, "value") else str(incident.priority),
            "status": incident.status.value if hasattr(incident.status, "value") else str(incident.status),
            "created_at": incident.created_at.isoformat(),
        }

        # Add affected services
        if hasattr(incident, "affected_services") and incident.affected_services:
            details["affected_services"] = list(incident.affected_services)

        # Add affected namespaces
        if hasattr(incident, "affected_namespaces") and incident.affected_namespaces:
            details["affected_namespaces"] = list(incident.affected_namespaces)

        # Add root cause if identified
        if hasattr(incident, "root_cause") and incident.root_cause:
            details["root_cause"] = incident.root_cause

        # Add remediation action if set
        if hasattr(incident, "remediation_action") and incident.remediation_action:
            details["remediation_action"] = incident.remediation_action

        # Add alert count
        if hasattr(incident, "alerts"):
            details["alert_count"] = len(incident.alerts)

        # Add log findings
        if hasattr(incident, "log_findings") and incident.log_findings:
            details["log_findings"] = incident.log_findings[:5]  # Limit to 5

        return details

    async def create_incident(
        self,
        incident: Any,
        service_id: str | None = None,
        dashboard_url: str | None = None,
        runbook_url: str | None = None,
    ) -> IncidentSyncResult:
        """Create a PagerDuty incident from a KubeAI-Ops incident.

        Args:
            incident: KubeAI-Ops incident object
            service_id: Override default service ID
            dashboard_url: URL to incident dashboard
            runbook_url: URL to runbook

        Returns:
            IncidentSyncResult with operation status
        """
        dedup_key = self._generate_dedup_key(incident.id)
        self._dedup_keys[incident.id] = dedup_key

        # Map priority to severity
        priority_value = incident.priority.value if hasattr(incident.priority, "value") else str(incident.priority)
        severity = self._map_priority_to_severity(priority_value)

        # Build links
        links = []
        if dashboard_url:
            links.append({"href": dashboard_url, "text": "Incident Dashboard"})
        if runbook_url:
            links.append({"href": runbook_url, "text": "Runbook"})

        # Build custom details
        custom_details = self._build_custom_details(incident)

        # Determine component and group
        component = None
        group = None
        if hasattr(incident, "affected_services") and incident.affected_services:
            component = next(iter(incident.affected_services), None)
        if hasattr(incident, "affected_namespaces") and incident.affected_namespaces:
            group = next(iter(incident.affected_namespaces), None)

        try:
            response = await self.client.send_event(
                action=EventAction.TRIGGER,
                dedup_key=dedup_key,
                summary=f"[{priority_value}] {incident.title}",
                severity=severity,
                source="kubeai-ops",
                component=component,
                group=group,
                event_class="incident",
                custom_details=custom_details,
                links=links if links else None,
            )

            self.logger.info(
                "Created PagerDuty incident",
                incident_id=incident.id,
                dedup_key=dedup_key,
                severity=severity.value,
            )

            return IncidentSyncResult(
                success=True,
                dedup_key=response.dedup_key or dedup_key,
                message=f"Incident created: {response.message}",
            )

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to create PagerDuty incident",
                incident_id=incident.id,
                error=str(e),
            )
            return IncidentSyncResult(
                success=False,
                message="Failed to create incident",
                error=str(e),
            )

    async def update_incident(
        self,
        incident_id: str,
        update_data: dict[str, Any],
    ) -> IncidentSyncResult:
        """Update a PagerDuty incident.

        This sends an acknowledge event with updated details.

        Args:
            incident_id: KubeAI-Ops incident ID
            update_data: Data to update (custom_details)

        Returns:
            IncidentSyncResult with operation status
        """
        dedup_key = self._dedup_keys.get(
            incident_id,
            self._generate_dedup_key(incident_id),
        )

        try:
            # For updates, we send an acknowledge event
            # This keeps the incident active while showing progress
            response = await self.client.send_event(
                action=EventAction.ACKNOWLEDGE,
                dedup_key=dedup_key,
            )

            self.logger.info(
                "Updated PagerDuty incident",
                incident_id=incident_id,
                dedup_key=dedup_key,
            )

            return IncidentSyncResult(
                success=True,
                dedup_key=response.dedup_key or dedup_key,
                message="Incident acknowledged",
            )

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to update PagerDuty incident",
                incident_id=incident_id,
                error=str(e),
            )
            return IncidentSyncResult(
                success=False,
                message="Failed to update incident",
                error=str(e),
            )

    async def resolve_incident(
        self,
        incident_id: str,
        resolution_note: str | None = None,
    ) -> IncidentSyncResult:
        """Resolve a PagerDuty incident.

        Args:
            incident_id: KubeAI-Ops incident ID
            resolution_note: Optional resolution note

        Returns:
            IncidentSyncResult with operation status
        """
        dedup_key = self._dedup_keys.get(
            incident_id,
            self._generate_dedup_key(incident_id),
        )

        try:
            response = await self.client.send_event(
                action=EventAction.RESOLVE,
                dedup_key=dedup_key,
            )

            # Clean up tracking
            self._dedup_keys.pop(incident_id, None)

            self.logger.info(
                "Resolved PagerDuty incident",
                incident_id=incident_id,
                dedup_key=dedup_key,
            )

            return IncidentSyncResult(
                success=True,
                dedup_key=response.dedup_key or dedup_key,
                message="Incident resolved",
            )

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to resolve PagerDuty incident",
                incident_id=incident_id,
                error=str(e),
            )
            return IncidentSyncResult(
                success=False,
                message="Failed to resolve incident",
                error=str(e),
            )

    async def sync_status(
        self,
        incident_id: str,
        new_status: str,
        actor: str = "kubeai-ops",
    ) -> IncidentSyncResult:
        """Sync incident status to PagerDuty.

        Args:
            incident_id: KubeAI-Ops incident ID
            new_status: New status value (open, investigating, mitigating, resolved)
            actor: Who/what is making the change

        Returns:
            IncidentSyncResult with operation status
        """
        # Map status to action
        action = STATUS_TO_ACTION.get(new_status)
        if not action:
            return IncidentSyncResult(
                success=False,
                message=f"Unknown status: {new_status}",
                error=f"Cannot map status '{new_status}' to PagerDuty action",
            )

        dedup_key = self._dedup_keys.get(
            incident_id,
            self._generate_dedup_key(incident_id),
        )

        try:
            response = await self.client.send_event(
                action=action,
                dedup_key=dedup_key,
            )

            # Clean up tracking if resolved
            if action == EventAction.RESOLVE:
                self._dedup_keys.pop(incident_id, None)

            self.logger.info(
                "Synced incident status to PagerDuty",
                incident_id=incident_id,
                new_status=new_status,
                action=action.value,
            )

            return IncidentSyncResult(
                success=True,
                dedup_key=response.dedup_key or dedup_key,
                message=f"Status synced: {action.value}",
            )

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to sync incident status",
                incident_id=incident_id,
                new_status=new_status,
                error=str(e),
            )
            return IncidentSyncResult(
                success=False,
                message="Failed to sync status",
                error=str(e),
            )

    async def get_incident(
        self,
        pagerduty_incident_id: str,
    ) -> PDIncident | None:
        """Get a PagerDuty incident by ID.

        Args:
            pagerduty_incident_id: PagerDuty incident ID

        Returns:
            PDIncident if found, None otherwise
        """
        try:
            response = await self.client.api_get(
                f"/incidents/{pagerduty_incident_id}",
            )
            incident_data = response.get("incident", {})
            if incident_data:
                return PDIncident.from_api_response(incident_data)
            return None

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to get PagerDuty incident",
                incident_id=pagerduty_incident_id,
                error=str(e),
            )
            return None

    async def list_incidents(
        self,
        statuses: list[PDIncidentStatus] | None = None,
        service_ids: list[str] | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 25,
    ) -> list[PDIncident]:
        """List PagerDuty incidents.

        Args:
            statuses: Filter by status
            service_ids: Filter by service IDs
            since: Start of time range
            until: End of time range
            limit: Maximum number of incidents to return

        Returns:
            List of PDIncident objects
        """
        params: dict[str, Any] = {
            "limit": limit,
            "sort_by": "created_at:desc",
        }

        if statuses:
            params["statuses[]"] = [s.value for s in statuses]
        if service_ids:
            params["service_ids[]"] = service_ids
        if since:
            params["since"] = since.isoformat()
        if until:
            params["until"] = until.isoformat()

        try:
            response = await self.client.api_get("/incidents", params=params)
            incidents_data = response.get("incidents", [])
            return [
                PDIncident.from_api_response(data)
                for data in incidents_data
            ]

        except PagerDutyAPIError as e:
            self.logger.error("Failed to list PagerDuty incidents", error=str(e))
            return []

    async def add_note(
        self,
        pagerduty_incident_id: str,
        note: str,
        user_email: str | None = None,
    ) -> bool:
        """Add a note to a PagerDuty incident.

        Args:
            pagerduty_incident_id: PagerDuty incident ID
            note: Note content
            user_email: Email of user adding the note (for API key)

        Returns:
            True if successful, False otherwise
        """
        try:
            data = {
                "note": {
                    "content": note,
                },
            }

            headers = {}
            if user_email:
                headers["From"] = user_email

            await self.client.api_post(
                f"/incidents/{pagerduty_incident_id}/notes",
                data=data,
            )

            self.logger.info(
                "Added note to PagerDuty incident",
                incident_id=pagerduty_incident_id,
            )
            return True

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to add note to incident",
                incident_id=pagerduty_incident_id,
                error=str(e),
            )
            return False

    async def trigger_escalation(
        self,
        pagerduty_incident_id: str,
        escalation_level: int = 1,
        user_email: str | None = None,
    ) -> bool:
        """Manually trigger escalation for an incident.

        Args:
            pagerduty_incident_id: PagerDuty incident ID
            escalation_level: Target escalation level (1-based)
            user_email: Email of user triggering escalation

        Returns:
            True if successful, False otherwise
        """
        try:
            # Get current incident to find escalation policy
            incident = await self.get_incident(pagerduty_incident_id)
            if not incident or not incident.escalation_policy_id:
                self.logger.warning(
                    "Cannot escalate: no escalation policy",
                    incident_id=pagerduty_incident_id,
                )
                return False

            # Snooze and wake to trigger escalation
            # This is a workaround - proper escalation requires specific API
            data = {
                "incident": {
                    "type": "incident",
                    "escalation_level": escalation_level,
                },
            }

            headers = {}
            if user_email:
                headers["From"] = user_email

            await self.client.api_put(
                f"/incidents/{pagerduty_incident_id}",
                data=data,
            )

            self.logger.info(
                "Triggered escalation for PagerDuty incident",
                incident_id=pagerduty_incident_id,
                escalation_level=escalation_level,
            )
            return True

        except PagerDutyAPIError as e:
            self.logger.error(
                "Failed to trigger escalation",
                incident_id=pagerduty_incident_id,
                error=str(e),
            )
            return False

    def get_dedup_key(self, incident_id: str) -> str | None:
        """Get the dedup key for a KubeAI-Ops incident.

        Args:
            incident_id: KubeAI-Ops incident ID

        Returns:
            Dedup key if tracked, None otherwise
        """
        return self._dedup_keys.get(incident_id)

    def set_dedup_key(self, incident_id: str, dedup_key: str) -> None:
        """Set the dedup key for a KubeAI-Ops incident.

        Args:
            incident_id: KubeAI-Ops incident ID
            dedup_key: PagerDuty dedup key
        """
        self._dedup_keys[incident_id] = dedup_key
