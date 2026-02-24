"""Opsgenie alert management for KubeAI-Ops incidents.

This module provides functionality to create, update, acknowledge, and close
Opsgenie alerts from KubeAI-Ops incidents. It handles priority mapping,
tag management, and alert lifecycle operations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, TYPE_CHECKING

import structlog
from pydantic import BaseModel, Field, field_validator

from .client import (
    OpsgenieClient,
    OpsgenieClientError,
    OpsgenieNotFoundError,
)

if TYPE_CHECKING:
    from ...models.incident import Incident, IncidentPriority

logger = structlog.get_logger(__name__)


class OpsgenieAlertPriority(str, Enum):
    """Opsgenie alert priority levels.

    P1 is the highest priority (critical), P5 is the lowest (informational).
    """

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"
    P5 = "P5"

    @classmethod
    def from_incident_priority(
        cls, priority: "IncidentPriority"
    ) -> "OpsgenieAlertPriority":
        """Map KubeAI-Ops incident priority to Opsgenie priority.

        Args:
            priority: KubeAI-Ops incident priority (P1-P4).

        Returns:
            Corresponding Opsgenie priority.
        """
        # Import here to avoid circular imports
        from ...models.incident import IncidentPriority

        mapping = {
            IncidentPriority.P1: cls.P1,
            IncidentPriority.P2: cls.P2,
            IncidentPriority.P3: cls.P3,
            IncidentPriority.P4: cls.P4,
        }
        return mapping.get(priority, cls.P3)

    @classmethod
    def from_severity(cls, severity: str) -> "OpsgenieAlertPriority":
        """Map severity string to Opsgenie priority.

        Args:
            severity: Severity string (critical, high, medium, low, info).

        Returns:
            Corresponding Opsgenie priority.
        """
        severity_lower = severity.lower()
        mapping = {
            "critical": cls.P1,
            "high": cls.P2,
            "medium": cls.P3,
            "low": cls.P4,
            "info": cls.P5,
            "warning": cls.P3,
        }
        return mapping.get(severity_lower, cls.P3)


class AlertStatus(str, Enum):
    """Opsgenie alert status values."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    CLOSED = "closed"


class OpsgenieAlertRequest(BaseModel):
    """Request model for creating an Opsgenie alert.

    This model validates and structures the alert creation request
    according to the Opsgenie API specification.
    """

    message: str = Field(
        ...,
        max_length=130,
        description="Alert message (max 130 characters)",
    )
    alias: str | None = Field(
        default=None,
        max_length=512,
        description="Unique identifier for alert deduplication",
    )
    description: str | None = Field(
        default=None,
        max_length=15000,
        description="Detailed description of the alert",
    )
    responders: list[dict[str, str]] = Field(
        default_factory=list,
        description="Teams/users/schedules to notify",
    )
    visible_to: list[dict[str, str]] = Field(
        default_factory=list,
        description="Teams/users who can see the alert",
    )
    actions: list[str] = Field(
        default_factory=list,
        description="Custom actions for the alert",
    )
    tags: list[str] = Field(
        default_factory=list,
        description="Tags for categorization",
    )
    details: dict[str, str] = Field(
        default_factory=dict,
        description="Custom properties (key-value pairs)",
    )
    entity: str | None = Field(
        default=None,
        max_length=512,
        description="Entity the alert is related to",
    )
    source: str = Field(
        default="KubeAI-Ops",
        max_length=100,
        description="Source of the alert",
    )
    priority: OpsgenieAlertPriority = Field(
        default=OpsgenieAlertPriority.P3,
        description="Alert priority (P1-P5)",
    )
    user: str | None = Field(
        default=None,
        max_length=100,
        description="User who created the alert",
    )
    note: str | None = Field(
        default=None,
        max_length=25000,
        description="Additional note for the alert",
    )

    @field_validator("message")
    @classmethod
    def truncate_message(cls, v: str) -> str:
        """Ensure message doesn't exceed max length."""
        if len(v) > 130:
            return v[:127] + "..."
        return v

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, v: list[str]) -> list[str]:
        """Ensure tags are valid (max 20 tags, each max 50 chars)."""
        validated = []
        for tag in v[:20]:  # Max 20 tags
            if len(tag) > 50:
                validated.append(tag[:50])
            else:
                validated.append(tag)
        return validated

    def to_api_payload(self) -> dict[str, Any]:
        """Convert to Opsgenie API payload format."""
        payload: dict[str, Any] = {
            "message": self.message,
            "priority": self.priority.value,
            "source": self.source,
        }

        if self.alias:
            payload["alias"] = self.alias
        if self.description:
            payload["description"] = self.description
        if self.responders:
            payload["responders"] = self.responders
        if self.visible_to:
            payload["visibleTo"] = self.visible_to
        if self.actions:
            payload["actions"] = self.actions
        if self.tags:
            payload["tags"] = self.tags
        if self.details:
            payload["details"] = self.details
        if self.entity:
            payload["entity"] = self.entity
        if self.user:
            payload["user"] = self.user
        if self.note:
            payload["note"] = self.note

        return payload


@dataclass
class OpsgenieAlert:
    """Represents an Opsgenie alert.

    This dataclass holds the alert data returned from the Opsgenie API,
    providing a structured representation for further processing.
    """

    id: str
    tiny_id: str
    alias: str
    message: str
    status: AlertStatus
    acknowledged: bool
    is_seen: bool
    tags: list[str]
    source: str
    owner: str
    priority: OpsgenieAlertPriority
    responders: list[dict[str, Any]]
    integration: dict[str, Any]
    report: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    details: dict[str, str] = field(default_factory=dict)
    description: str = ""
    entity: str = ""
    count: int = 1

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "OpsgenieAlert":
        """Create an OpsgenieAlert from API response data.

        Args:
            data: Alert data from Opsgenie API.

        Returns:
            OpsgenieAlert instance.
        """
        # Parse datetime strings
        created_at = data.get("createdAt", "")
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(
                created_at.replace("Z", "+00:00")
            )
        elif not isinstance(created_at, datetime):
            created_at = datetime.now(timezone.utc)

        updated_at = data.get("updatedAt", "")
        if isinstance(updated_at, str):
            updated_at = datetime.fromisoformat(
                updated_at.replace("Z", "+00:00")
            )
        elif not isinstance(updated_at, datetime):
            updated_at = datetime.now(timezone.utc)

        # Parse priority
        priority_str = data.get("priority", "P3")
        try:
            priority = OpsgenieAlertPriority(priority_str)
        except ValueError:
            priority = OpsgenieAlertPriority.P3

        # Parse status
        status_str = data.get("status", "open")
        try:
            status = AlertStatus(status_str)
        except ValueError:
            status = AlertStatus.OPEN

        return cls(
            id=data.get("id", ""),
            tiny_id=data.get("tinyId", ""),
            alias=data.get("alias", ""),
            message=data.get("message", ""),
            status=status,
            acknowledged=data.get("acknowledged", False),
            is_seen=data.get("isSeen", False),
            tags=data.get("tags", []),
            source=data.get("source", ""),
            owner=data.get("owner", ""),
            priority=priority,
            responders=data.get("responders", []),
            integration=data.get("integration", {}),
            report=data.get("report", {}),
            created_at=created_at,
            updated_at=updated_at,
            details=data.get("details", {}),
            description=data.get("description", ""),
            entity=data.get("entity", ""),
            count=data.get("count", 1),
        )


@dataclass
class AlertOperationResult:
    """Result of an alert operation.

    Attributes:
        success: Whether the operation was successful.
        message: Human-readable result message.
        alert_id: Opsgenie alert ID if applicable.
        request_id: Opsgenie request ID for tracking.
        data: Additional response data.
    """

    success: bool
    message: str
    alert_id: str | None = None
    request_id: str | None = None
    data: dict[str, Any] = field(default_factory=dict)


class OpsgenieAlertManager:
    """Manager for Opsgenie alert operations.

    This class provides high-level methods for creating, updating,
    acknowledging, and closing Opsgenie alerts from KubeAI-Ops incidents.

    Example:
        client = OpsgenieClient()
        manager = OpsgenieAlertManager(client)

        # Create alert from incident
        result = await manager.create_alert_from_incident(incident)

        # Add note to alert
        await manager.add_note(alert_id, "Investigation started")

        # Close the alert
        await manager.close_alert(alert_id, "Issue resolved")
    """

    def __init__(
        self,
        client: OpsgenieClient,
        default_responders: list[dict[str, str]] | None = None,
        default_tags: list[str] | None = None,
    ) -> None:
        """Initialize the alert manager.

        Args:
            client: Opsgenie API client.
            default_responders: Default responders for new alerts.
            default_tags: Default tags to add to all alerts.
        """
        self.client = client
        self.default_responders = default_responders or []
        self.default_tags = default_tags or ["kubeai-ops", "auto-generated"]
        self.logger = logger.bind(component="opsgenie_alert_manager")

        # Track alert aliases for incident correlation
        self._alert_cache: dict[str, str] = {}  # incident_id -> alert_id

    async def create_alert(
        self,
        request: OpsgenieAlertRequest,
    ) -> AlertOperationResult:
        """Create a new Opsgenie alert.

        Args:
            request: Alert creation request.

        Returns:
            Result of the creation operation.
        """
        try:
            # Merge default tags
            all_tags = list(set(self.default_tags + request.tags))
            request.tags = all_tags[:20]  # Max 20 tags

            # Merge default responders
            if not request.responders and self.default_responders:
                request.responders = self.default_responders

            payload = request.to_api_payload()
            response = await self.client.post("/v2/alerts", json=payload)

            result = response.get("result", "")
            request_id = response.get("requestId", "")
            alert_id = response.get("alertId", "")

            # Cache the mapping if we have an alias
            if request.alias and alert_id:
                self._alert_cache[request.alias] = alert_id

            self.logger.info(
                "Created Opsgenie alert",
                alert_id=alert_id,
                request_id=request_id,
                alias=request.alias,
                priority=request.priority.value,
            )

            return AlertOperationResult(
                success=True,
                message=result or "Alert created successfully",
                alert_id=alert_id,
                request_id=request_id,
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to create Opsgenie alert",
                error=str(e),
                alias=request.alias,
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to create alert: {e}",
                data=e.response_data,
            )

    async def create_alert_from_incident(
        self,
        incident: "Incident",
        responders: list[dict[str, str]] | None = None,
        additional_tags: list[str] | None = None,
        include_details: bool = True,
    ) -> AlertOperationResult:
        """Create an Opsgenie alert from a KubeAI-Ops incident.

        Args:
            incident: KubeAI-Ops incident to create alert for.
            responders: Specific responders for this alert.
            additional_tags: Additional tags to add.
            include_details: Whether to include incident details.

        Returns:
            Result of the creation operation.
        """
        # Build message (max 130 chars)
        message = f"[{incident.priority.value}] {incident.title}"
        if len(message) > 130:
            message = message[:127] + "..."

        # Build description
        description_parts = [incident.description]

        if incident.root_cause:
            description_parts.append(f"\n\n**Root Cause:**\n{incident.root_cause}")

        if incident.remediation_action:
            description_parts.append(
                f"\n\n**Recommended Action:**\n{incident.remediation_action}"
            )

        if incident.affected_services:
            services = ", ".join(sorted(incident.affected_services))
            description_parts.append(f"\n\n**Affected Services:** {services}")

        if incident.log_findings:
            findings = "\n- ".join(incident.log_findings[:5])
            description_parts.append(f"\n\n**Log Findings:**\n- {findings}")

        description = "".join(description_parts)

        # Build tags
        tags = list(additional_tags or [])
        tags.append(f"priority:{incident.priority.value}")
        tags.append(f"status:{incident.status.value}")

        for service in list(incident.affected_services)[:5]:
            tags.append(f"service:{service}")

        for namespace in list(incident.affected_namespaces)[:3]:
            tags.append(f"namespace:{namespace}")

        # Build details
        details: dict[str, str] = {}
        if include_details:
            details["incident_id"] = incident.id
            details["priority"] = incident.priority.value
            details["status"] = incident.status.value
            details["created_at"] = incident.created_at.isoformat()
            details["alert_count"] = str(len(incident.alerts))

            if incident.affected_services:
                details["affected_services"] = ", ".join(
                    sorted(incident.affected_services)
                )

            if incident.root_cause:
                # Truncate root cause for details field
                details["root_cause"] = incident.root_cause[:500]

        # Map priority
        priority = OpsgenieAlertPriority.from_incident_priority(incident.priority)

        # Create alert request
        request = OpsgenieAlertRequest(
            message=message,
            alias=f"kubeai-ops-{incident.id}",
            description=description[:15000],  # Max 15000 chars
            priority=priority,
            tags=tags,
            details=details,
            responders=responders or self.default_responders,
            entity=next(iter(incident.affected_services), None),
            source="KubeAI-Ops AI Incident Agent",
        )

        result = await self.create_alert(request)

        # Cache the mapping
        if result.success and result.alert_id:
            self._alert_cache[incident.id] = result.alert_id

        return result

    async def get_alert(
        self,
        identifier: str,
        identifier_type: str = "id",
    ) -> OpsgenieAlert | None:
        """Get an alert by identifier.

        Args:
            identifier: Alert ID, alias, or tiny ID.
            identifier_type: Type of identifier ("id", "alias", "tiny").

        Returns:
            OpsgenieAlert if found, None otherwise.
        """
        try:
            params = {"identifierType": identifier_type}
            response = await self.client.get(
                f"/v2/alerts/{identifier}",
                params=params,
            )

            data = response.get("data", {})
            if data:
                return OpsgenieAlert.from_api_response(data)
            return None

        except OpsgenieNotFoundError:
            return None
        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to get alert",
                identifier=identifier,
                error=str(e),
            )
            return None

    async def acknowledge_alert(
        self,
        identifier: str,
        identifier_type: str = "id",
        user: str | None = None,
        note: str | None = None,
    ) -> AlertOperationResult:
        """Acknowledge an alert.

        Args:
            identifier: Alert ID or alias.
            identifier_type: Type of identifier.
            user: User performing the acknowledgment.
            note: Note to add with acknowledgment.

        Returns:
            Result of the operation.
        """
        try:
            payload: dict[str, Any] = {}
            if user:
                payload["user"] = user
            if note:
                payload["note"] = note

            params = {"identifierType": identifier_type}
            response = await self.client.post(
                f"/v2/alerts/{identifier}/acknowledge",
                json=payload,
                params=params,
            )

            self.logger.info(
                "Acknowledged alert",
                identifier=identifier,
                user=user,
            )

            return AlertOperationResult(
                success=True,
                message="Alert acknowledged",
                request_id=response.get("requestId"),
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to acknowledge alert",
                identifier=identifier,
                error=str(e),
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to acknowledge: {e}",
                data=e.response_data,
            )

    async def close_alert(
        self,
        identifier: str,
        identifier_type: str = "id",
        user: str | None = None,
        note: str | None = None,
    ) -> AlertOperationResult:
        """Close an alert.

        Args:
            identifier: Alert ID or alias.
            identifier_type: Type of identifier.
            user: User closing the alert.
            note: Closing note.

        Returns:
            Result of the operation.
        """
        try:
            payload: dict[str, Any] = {}
            if user:
                payload["user"] = user
            if note:
                payload["note"] = note

            params = {"identifierType": identifier_type}
            response = await self.client.post(
                f"/v2/alerts/{identifier}/close",
                json=payload,
                params=params,
            )

            self.logger.info(
                "Closed alert",
                identifier=identifier,
                user=user,
            )

            return AlertOperationResult(
                success=True,
                message="Alert closed",
                request_id=response.get("requestId"),
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to close alert",
                identifier=identifier,
                error=str(e),
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to close: {e}",
                data=e.response_data,
            )

    async def close_alert_for_incident(
        self,
        incident_id: str,
        resolution_note: str | None = None,
    ) -> AlertOperationResult:
        """Close the Opsgenie alert associated with an incident.

        Args:
            incident_id: KubeAI-Ops incident ID.
            resolution_note: Resolution note to add.

        Returns:
            Result of the operation.
        """
        alias = f"kubeai-ops-{incident_id}"
        return await self.close_alert(
            identifier=alias,
            identifier_type="alias",
            note=resolution_note or f"Incident {incident_id} resolved",
        )

    async def add_note(
        self,
        identifier: str,
        note: str,
        identifier_type: str = "id",
        user: str | None = None,
    ) -> AlertOperationResult:
        """Add a note to an alert.

        Args:
            identifier: Alert ID or alias.
            note: Note content (max 25000 chars).
            identifier_type: Type of identifier.
            user: User adding the note.

        Returns:
            Result of the operation.
        """
        try:
            payload: dict[str, Any] = {"note": note[:25000]}
            if user:
                payload["user"] = user

            params = {"identifierType": identifier_type}
            response = await self.client.post(
                f"/v2/alerts/{identifier}/notes",
                json=payload,
                params=params,
            )

            self.logger.debug(
                "Added note to alert",
                identifier=identifier,
                note_length=len(note),
            )

            return AlertOperationResult(
                success=True,
                message="Note added",
                request_id=response.get("requestId"),
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to add note",
                identifier=identifier,
                error=str(e),
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to add note: {e}",
                data=e.response_data,
            )

    async def add_tags(
        self,
        identifier: str,
        tags: list[str],
        identifier_type: str = "id",
        user: str | None = None,
    ) -> AlertOperationResult:
        """Add tags to an alert.

        Args:
            identifier: Alert ID or alias.
            tags: Tags to add.
            identifier_type: Type of identifier.
            user: User adding the tags.

        Returns:
            Result of the operation.
        """
        try:
            # Validate tags
            validated_tags = [tag[:50] for tag in tags[:20]]

            payload: dict[str, Any] = {"tags": validated_tags}
            if user:
                payload["user"] = user

            params = {"identifierType": identifier_type}
            response = await self.client.post(
                f"/v2/alerts/{identifier}/tags",
                json=payload,
                params=params,
            )

            self.logger.debug(
                "Added tags to alert",
                identifier=identifier,
                tags=validated_tags,
            )

            return AlertOperationResult(
                success=True,
                message="Tags added",
                request_id=response.get("requestId"),
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to add tags",
                identifier=identifier,
                error=str(e),
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to add tags: {e}",
                data=e.response_data,
            )

    async def update_priority(
        self,
        identifier: str,
        priority: OpsgenieAlertPriority,
        identifier_type: str = "id",
    ) -> AlertOperationResult:
        """Update alert priority.

        Args:
            identifier: Alert ID or alias.
            priority: New priority level.
            identifier_type: Type of identifier.

        Returns:
            Result of the operation.
        """
        try:
            payload = {"priority": priority.value}
            params = {"identifierType": identifier_type}

            response = await self.client.patch(
                f"/v2/alerts/{identifier}/priority",
                json=payload,
            )

            self.logger.info(
                "Updated alert priority",
                identifier=identifier,
                priority=priority.value,
            )

            return AlertOperationResult(
                success=True,
                message=f"Priority updated to {priority.value}",
                request_id=response.get("requestId"),
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to update priority",
                identifier=identifier,
                error=str(e),
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to update priority: {e}",
                data=e.response_data,
            )

    async def escalate_alert(
        self,
        identifier: str,
        escalation_id: str,
        identifier_type: str = "id",
        user: str | None = None,
        note: str | None = None,
    ) -> AlertOperationResult:
        """Escalate an alert to a specific escalation policy.

        Args:
            identifier: Alert ID or alias.
            escalation_id: ID of the escalation policy.
            identifier_type: Type of identifier.
            user: User performing the escalation.
            note: Note to add with escalation.

        Returns:
            Result of the operation.
        """
        try:
            payload: dict[str, Any] = {
                "escalation": {"id": escalation_id},
            }
            if user:
                payload["user"] = user
            if note:
                payload["note"] = note

            params = {"identifierType": identifier_type}
            response = await self.client.post(
                f"/v2/alerts/{identifier}/escalate",
                json=payload,
                params=params,
            )

            self.logger.info(
                "Escalated alert",
                identifier=identifier,
                escalation_id=escalation_id,
            )

            return AlertOperationResult(
                success=True,
                message="Alert escalated",
                request_id=response.get("requestId"),
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to escalate alert",
                identifier=identifier,
                error=str(e),
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to escalate: {e}",
                data=e.response_data,
            )

    async def assign_alert(
        self,
        identifier: str,
        owner_id: str,
        owner_type: str = "user",
        identifier_type: str = "id",
        user: str | None = None,
        note: str | None = None,
    ) -> AlertOperationResult:
        """Assign an alert to a user or team.

        Args:
            identifier: Alert ID or alias.
            owner_id: ID or username of the new owner.
            owner_type: Type of owner ("user" or "team").
            identifier_type: Type of identifier.
            user: User performing the assignment.
            note: Note to add with assignment.

        Returns:
            Result of the operation.
        """
        try:
            payload: dict[str, Any] = {
                "owner": {
                    "id": owner_id,
                    "type": owner_type,
                },
            }
            if user:
                payload["user"] = user
            if note:
                payload["note"] = note

            params = {"identifierType": identifier_type}
            response = await self.client.post(
                f"/v2/alerts/{identifier}/assign",
                json=payload,
                params=params,
            )

            self.logger.info(
                "Assigned alert",
                identifier=identifier,
                owner_id=owner_id,
                owner_type=owner_type,
            )

            return AlertOperationResult(
                success=True,
                message=f"Alert assigned to {owner_id}",
                request_id=response.get("requestId"),
                data=response,
            )

        except OpsgenieClientError as e:
            self.logger.error(
                "Failed to assign alert",
                identifier=identifier,
                error=str(e),
            )
            return AlertOperationResult(
                success=False,
                message=f"Failed to assign: {e}",
                data=e.response_data,
            )

    async def list_alerts(
        self,
        query: str | None = None,
        limit: int = 20,
        offset: int = 0,
        sort: str = "createdAt",
        order: str = "desc",
    ) -> list[OpsgenieAlert]:
        """List alerts with optional filtering.

        Args:
            query: Opsgenie search query.
            limit: Maximum number of alerts to return (max 100).
            offset: Pagination offset.
            sort: Sort field.
            order: Sort order ("asc" or "desc").

        Returns:
            List of matching alerts.
        """
        try:
            params: dict[str, Any] = {
                "limit": min(limit, 100),
                "offset": offset,
                "sort": sort,
                "order": order,
            }
            if query:
                params["query"] = query

            response = await self.client.get("/v2/alerts", params=params)
            data_list = response.get("data", [])

            return [OpsgenieAlert.from_api_response(item) for item in data_list]

        except OpsgenieClientError as e:
            self.logger.error("Failed to list alerts", error=str(e))
            return []

    async def get_alert_for_incident(
        self,
        incident_id: str,
    ) -> OpsgenieAlert | None:
        """Get the Opsgenie alert for a KubeAI-Ops incident.

        Args:
            incident_id: KubeAI-Ops incident ID.

        Returns:
            OpsgenieAlert if found, None otherwise.
        """
        alias = f"kubeai-ops-{incident_id}"
        return await self.get_alert(alias, identifier_type="alias")

    async def update_alert_from_incident(
        self,
        incident: "Incident",
        note: str | None = None,
    ) -> AlertOperationResult:
        """Update an existing alert with current incident state.

        Args:
            incident: Updated KubeAI-Ops incident.
            note: Optional note to add.

        Returns:
            Result of the update operation.
        """
        alias = f"kubeai-ops-{incident.id}"
        results: list[AlertOperationResult] = []

        # Update priority if changed
        new_priority = OpsgenieAlertPriority.from_incident_priority(incident.priority)
        existing = await self.get_alert(alias, identifier_type="alias")

        if existing and existing.priority != new_priority:
            result = await self.update_priority(
                alias,
                new_priority,
                identifier_type="alias",
            )
            results.append(result)

        # Add note if provided or if there's new information
        if note:
            result = await self.add_note(alias, note, identifier_type="alias")
            results.append(result)
        elif incident.root_cause and existing:
            # Add root cause as note if newly identified
            if "root_cause" not in existing.details:
                result = await self.add_note(
                    alias,
                    f"Root cause identified: {incident.root_cause}",
                    identifier_type="alias",
                )
                results.append(result)

        # Add new tags
        new_tags = [f"status:{incident.status.value}"]
        result = await self.add_tags(alias, new_tags, identifier_type="alias")
        results.append(result)

        # Check if any operations failed
        failed = [r for r in results if not r.success]
        if failed:
            return AlertOperationResult(
                success=False,
                message=f"Some updates failed: {', '.join(r.message for r in failed)}",
            )

        return AlertOperationResult(
            success=True,
            message="Alert updated successfully",
        )
