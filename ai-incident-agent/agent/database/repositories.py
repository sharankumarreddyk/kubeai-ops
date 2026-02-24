"""Repository pattern implementations for database access."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from agent.database.models import (
    ActionType,
    Alert,
    AlertSeverity,
    AlertStatus,
    CooldownEntry,
    EventType,
    Incident,
    IncidentEvent,
    IncidentPriority,
    IncidentStatus,
    RemediationAction,
    RemediationStatus,
)
from agent.utils.logging import get_logger

logger = get_logger(__name__)


class IncidentRepository:
    """Repository for Incident operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository with database session.

        Args:
            session: Async database session.
        """
        self.session = session

    async def create(
        self,
        title: str,
        description: str | None = None,
        priority: IncidentPriority = IncidentPriority.P3,
        status: IncidentStatus = IncidentStatus.OPEN,
        metadata: dict[str, Any] | None = None,
    ) -> Incident:
        """Create a new incident.

        Args:
            title: Incident title.
            description: Incident description.
            priority: Incident priority level.
            status: Initial status.
            metadata: Additional metadata.

        Returns:
            Created Incident instance.
        """
        incident = Incident(
            title=title,
            description=description,
            priority=priority,
            status=status,
            metadata=metadata,
        )
        self.session.add(incident)
        await self.session.flush()
        await self.session.refresh(incident)

        logger.info(
            "Created incident",
            incident_id=incident.id,
            title=title,
            priority=priority.value,
        )
        return incident

    async def get_by_id(
        self,
        incident_id: str,
        include_relations: bool = False,
    ) -> Incident | None:
        """Get incident by ID.

        Args:
            incident_id: The incident ID.
            include_relations: Whether to eagerly load relationships.

        Returns:
            Incident instance or None if not found.
        """
        query = select(Incident).where(Incident.id == incident_id)

        if include_relations:
            query = query.options(
                selectinload(Incident.alerts),
                selectinload(Incident.events),
                selectinload(Incident.remediation_actions),
            )

        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def list_all(
        self,
        limit: int = 100,
        offset: int = 0,
        include_relations: bool = False,
    ) -> list[Incident]:
        """List all incidents with pagination.

        Args:
            limit: Maximum number of results.
            offset: Number of results to skip.
            include_relations: Whether to eagerly load relationships.

        Returns:
            List of Incident instances.
        """
        query = (
            select(Incident)
            .order_by(Incident.created_at.desc())
            .limit(limit)
            .offset(offset)
        )

        if include_relations:
            query = query.options(
                selectinload(Incident.alerts),
                selectinload(Incident.events),
                selectinload(Incident.remediation_actions),
            )

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_status(
        self,
        incident_id: str,
        status: IncidentStatus,
        resolved_at: datetime | None = None,
    ) -> Incident | None:
        """Update incident status.

        Args:
            incident_id: The incident ID.
            status: New status.
            resolved_at: Resolution timestamp (auto-set for RESOLVED status).

        Returns:
            Updated Incident or None if not found.
        """
        update_data: dict[str, Any] = {"status": status}

        if status == IncidentStatus.RESOLVED and resolved_at is None:
            update_data["resolved_at"] = datetime.now(timezone.utc)
        elif resolved_at:
            update_data["resolved_at"] = resolved_at

        stmt = (
            update(Incident)
            .where(Incident.id == incident_id)
            .values(**update_data)
            .returning(Incident)
        )
        result = await self.session.execute(stmt)
        incident = result.scalar_one_or_none()

        if incident:
            logger.info(
                "Updated incident status",
                incident_id=incident_id,
                new_status=status.value,
            )

        return incident

    async def add_event(
        self,
        incident_id: str,
        event_type: EventType,
        description: str | None = None,
        metadata: dict[str, Any] | None = None,
        actor: str | None = None,
    ) -> IncidentEvent:
        """Add an event to an incident timeline.

        Args:
            incident_id: The incident ID.
            event_type: Type of event.
            description: Event description.
            metadata: Additional event data.
            actor: Who/what triggered the event.

        Returns:
            Created IncidentEvent instance.
        """
        event = IncidentEvent(
            incident_id=incident_id,
            event_type=event_type,
            description=description,
            metadata=metadata,
            actor=actor,
        )
        self.session.add(event)
        await self.session.flush()
        await self.session.refresh(event)

        logger.debug(
            "Added incident event",
            incident_id=incident_id,
            event_type=event_type.value,
        )
        return event

    async def get_open_incidents(
        self,
        priority: IncidentPriority | None = None,
    ) -> list[Incident]:
        """Get all open (non-resolved/closed) incidents.

        Args:
            priority: Optional filter by priority.

        Returns:
            List of open Incident instances.
        """
        conditions = [
            Incident.status.not_in([IncidentStatus.RESOLVED, IncidentStatus.CLOSED])
        ]

        if priority:
            conditions.append(Incident.priority == priority)

        query = (
            select(Incident)
            .where(and_(*conditions))
            .order_by(Incident.priority, Incident.created_at)
        )

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def search(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        status: IncidentStatus | list[IncidentStatus] | None = None,
        priority: IncidentPriority | list[IncidentPriority] | None = None,
        search_text: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Incident]:
        """Search incidents with various filters.

        Args:
            start_time: Filter by created_at >= start_time.
            end_time: Filter by created_at <= end_time.
            status: Filter by status (single or multiple).
            priority: Filter by priority (single or multiple).
            search_text: Search in title and description.
            limit: Maximum number of results.
            offset: Number of results to skip.

        Returns:
            List of matching Incident instances.
        """
        conditions = []

        if start_time:
            conditions.append(Incident.created_at >= start_time)
        if end_time:
            conditions.append(Incident.created_at <= end_time)

        if status:
            if isinstance(status, list):
                conditions.append(Incident.status.in_(status))
            else:
                conditions.append(Incident.status == status)

        if priority:
            if isinstance(priority, list):
                conditions.append(Incident.priority.in_(priority))
            else:
                conditions.append(Incident.priority == priority)

        if search_text:
            search_pattern = f"%{search_text}%"
            conditions.append(
                or_(
                    Incident.title.ilike(search_pattern),
                    Incident.description.ilike(search_pattern),
                )
            )

        query = select(Incident).order_by(Incident.created_at.desc())

        if conditions:
            query = query.where(and_(*conditions))

        query = query.limit(limit).offset(offset)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def set_root_cause(
        self,
        incident_id: str,
        root_cause: str,
    ) -> Incident | None:
        """Set the root cause for an incident.

        Args:
            incident_id: The incident ID.
            root_cause: Root cause description.

        Returns:
            Updated Incident or None if not found.
        """
        stmt = (
            update(Incident)
            .where(Incident.id == incident_id)
            .values(root_cause=root_cause)
            .returning(Incident)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def set_remediation_summary(
        self,
        incident_id: str,
        summary: str,
    ) -> Incident | None:
        """Set the remediation summary for an incident.

        Args:
            incident_id: The incident ID.
            summary: Remediation summary.

        Returns:
            Updated Incident or None if not found.
        """
        stmt = (
            update(Incident)
            .where(Incident.id == incident_id)
            .values(remediation_summary=summary)
            .returning(Incident)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()


class AlertRepository:
    """Repository for Alert operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository with database session.

        Args:
            session: Async database session.
        """
        self.session = session

    async def create(
        self,
        fingerprint: str,
        name: str,
        starts_at: datetime,
        severity: AlertSeverity = AlertSeverity.INFO,
        status: AlertStatus = AlertStatus.FIRING,
        labels: dict[str, str] | None = None,
        annotations: dict[str, str] | None = None,
        incident_id: str | None = None,
        ends_at: datetime | None = None,
    ) -> Alert:
        """Create a new alert.

        Args:
            fingerprint: Unique alert fingerprint.
            name: Alert name.
            starts_at: When the alert started.
            severity: Alert severity.
            status: Alert status.
            labels: Alert labels.
            annotations: Alert annotations.
            incident_id: Associated incident ID.
            ends_at: When the alert ended.

        Returns:
            Created Alert instance.
        """
        alert = Alert(
            fingerprint=fingerprint,
            name=name,
            starts_at=starts_at,
            severity=severity,
            status=status,
            labels=labels,
            annotations=annotations,
            incident_id=incident_id,
            ends_at=ends_at,
        )
        self.session.add(alert)
        await self.session.flush()
        await self.session.refresh(alert)

        logger.info(
            "Created alert",
            alert_id=alert.id,
            fingerprint=fingerprint,
            name=name,
        )
        return alert

    async def get_by_id(self, alert_id: str) -> Alert | None:
        """Get alert by ID.

        Args:
            alert_id: The alert ID.

        Returns:
            Alert instance or None if not found.
        """
        query = select(Alert).where(Alert.id == alert_id)
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_by_fingerprint(
        self,
        fingerprint: str,
        active_only: bool = True,
    ) -> Alert | None:
        """Get alert by fingerprint.

        Args:
            fingerprint: Alert fingerprint.
            active_only: Only return firing alerts.

        Returns:
            Alert instance or None if not found.
        """
        conditions = [Alert.fingerprint == fingerprint]

        if active_only:
            conditions.append(Alert.status == AlertStatus.FIRING)

        query = (
            select(Alert)
            .where(and_(*conditions))
            .order_by(Alert.starts_at.desc())
            .limit(1)
        )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def update_status(
        self,
        alert_id: str,
        status: AlertStatus,
        ends_at: datetime | None = None,
    ) -> Alert | None:
        """Update alert status.

        Args:
            alert_id: The alert ID.
            status: New status.
            ends_at: When the alert ended.

        Returns:
            Updated Alert or None if not found.
        """
        update_data: dict[str, Any] = {"status": status}

        if status == AlertStatus.RESOLVED and ends_at is None:
            update_data["ends_at"] = datetime.now(timezone.utc)
        elif ends_at:
            update_data["ends_at"] = ends_at

        stmt = (
            update(Alert)
            .where(Alert.id == alert_id)
            .values(**update_data)
            .returning(Alert)
        )
        result = await self.session.execute(stmt)
        alert = result.scalar_one_or_none()

        if alert:
            logger.info(
                "Updated alert status",
                alert_id=alert_id,
                new_status=status.value,
            )

        return alert

    async def get_active_alerts(
        self,
        severity: AlertSeverity | None = None,
        incident_id: str | None = None,
    ) -> list[Alert]:
        """Get all active (firing) alerts.

        Args:
            severity: Optional filter by severity.
            incident_id: Optional filter by incident.

        Returns:
            List of active Alert instances.
        """
        conditions = [Alert.status == AlertStatus.FIRING]

        if severity:
            conditions.append(Alert.severity == severity)
        if incident_id:
            conditions.append(Alert.incident_id == incident_id)

        query = (
            select(Alert)
            .where(and_(*conditions))
            .order_by(Alert.severity, Alert.starts_at)
        )

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_alerts_for_incident(self, incident_id: str) -> list[Alert]:
        """Get all alerts associated with an incident.

        Args:
            incident_id: The incident ID.

        Returns:
            List of Alert instances.
        """
        query = (
            select(Alert)
            .where(Alert.incident_id == incident_id)
            .order_by(Alert.starts_at)
        )
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def link_to_incident(
        self,
        alert_id: str,
        incident_id: str,
    ) -> Alert | None:
        """Link an alert to an incident.

        Args:
            alert_id: The alert ID.
            incident_id: The incident ID.

        Returns:
            Updated Alert or None if not found.
        """
        stmt = (
            update(Alert)
            .where(Alert.id == alert_id)
            .values(incident_id=incident_id)
            .returning(Alert)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()


class RemediationRepository:
    """Repository for RemediationAction operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository with database session.

        Args:
            session: Async database session.
        """
        self.session = session

    async def create(
        self,
        incident_id: str,
        action_type: ActionType,
        parameters: dict[str, Any] | None = None,
        status: RemediationStatus = RemediationStatus.PENDING,
    ) -> RemediationAction:
        """Create a new remediation action.

        Args:
            incident_id: Associated incident ID.
            action_type: Type of action.
            parameters: Action parameters.
            status: Initial status.

        Returns:
            Created RemediationAction instance.
        """
        action = RemediationAction(
            incident_id=incident_id,
            action_type=action_type,
            parameters=parameters,
            status=status,
        )
        self.session.add(action)
        await self.session.flush()
        await self.session.refresh(action)

        logger.info(
            "Created remediation action",
            action_id=action.id,
            incident_id=incident_id,
            action_type=action_type.value,
        )
        return action

    async def get_by_id(self, action_id: str) -> RemediationAction | None:
        """Get remediation action by ID.

        Args:
            action_id: The action ID.

        Returns:
            RemediationAction instance or None if not found.
        """
        query = select(RemediationAction).where(RemediationAction.id == action_id)
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_by_incident(
        self,
        incident_id: str,
        status: RemediationStatus | None = None,
    ) -> list[RemediationAction]:
        """Get all remediation actions for an incident.

        Args:
            incident_id: The incident ID.
            status: Optional filter by status.

        Returns:
            List of RemediationAction instances.
        """
        conditions = [RemediationAction.incident_id == incident_id]

        if status:
            conditions.append(RemediationAction.status == status)

        query = (
            select(RemediationAction)
            .where(and_(*conditions))
            .order_by(RemediationAction.created_at)
        )

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def update_status(
        self,
        action_id: str,
        status: RemediationStatus,
        result_text: str | None = None,
        error_message: str | None = None,
        executed_at: datetime | None = None,
        completed_at: datetime | None = None,
        executed_by: str | None = None,
    ) -> RemediationAction | None:
        """Update remediation action status.

        Args:
            action_id: The action ID.
            status: New status.
            result_text: Action result.
            error_message: Error message if failed.
            executed_at: When execution started.
            completed_at: When execution completed.
            executed_by: Who executed the action.

        Returns:
            Updated RemediationAction or None if not found.
        """
        update_data: dict[str, Any] = {"status": status}

        if result_text is not None:
            update_data["result"] = result_text
        if error_message is not None:
            update_data["error_message"] = error_message
        if executed_at is not None:
            update_data["executed_at"] = executed_at
        if completed_at is not None:
            update_data["completed_at"] = completed_at
        if executed_by is not None:
            update_data["executed_by"] = executed_by

        # Auto-set timestamps based on status
        now = datetime.now(timezone.utc)
        if status == RemediationStatus.IN_PROGRESS and "executed_at" not in update_data:
            update_data["executed_at"] = now
        if status in (
            RemediationStatus.COMPLETED,
            RemediationStatus.FAILED,
        ) and "completed_at" not in update_data:
            update_data["completed_at"] = now

        stmt = (
            update(RemediationAction)
            .where(RemediationAction.id == action_id)
            .values(**update_data)
            .returning(RemediationAction)
        )
        result = await self.session.execute(stmt)
        action = result.scalar_one_or_none()

        if action:
            logger.info(
                "Updated remediation action status",
                action_id=action_id,
                new_status=status.value,
            )

        return action

    async def approve(
        self,
        action_id: str,
        approved_by: str,
    ) -> RemediationAction | None:
        """Approve a remediation action.

        Args:
            action_id: The action ID.
            approved_by: Who approved the action.

        Returns:
            Updated RemediationAction or None if not found.
        """
        stmt = (
            update(RemediationAction)
            .where(RemediationAction.id == action_id)
            .values(
                status=RemediationStatus.APPROVED,
                approved_by=approved_by,
            )
            .returning(RemediationAction)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_pending_actions(
        self,
        action_type: ActionType | None = None,
    ) -> list[RemediationAction]:
        """Get all pending remediation actions.

        Args:
            action_type: Optional filter by action type.

        Returns:
            List of pending RemediationAction instances.
        """
        conditions = [
            RemediationAction.status.in_([
                RemediationStatus.PENDING,
                RemediationStatus.APPROVED,
            ])
        ]

        if action_type:
            conditions.append(RemediationAction.action_type == action_type)

        query = (
            select(RemediationAction)
            .where(and_(*conditions))
            .order_by(RemediationAction.created_at)
        )

        result = await self.session.execute(query)
        return list(result.scalars().all())


class CooldownRepository:
    """Repository for CooldownEntry operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository with database session.

        Args:
            session: Async database session.
        """
        self.session = session

    async def create(
        self,
        resource_type: str,
        resource_name: str,
        action_type: ActionType,
        expires_at: datetime,
        metadata: dict[str, Any] | None = None,
    ) -> CooldownEntry:
        """Create a new cooldown entry.

        Args:
            resource_type: Type of resource (e.g., "pod", "deployment").
            resource_name: Name of the resource.
            action_type: Type of action being rate-limited.
            expires_at: When the cooldown expires.
            metadata: Additional metadata.

        Returns:
            Created CooldownEntry instance.
        """
        entry = CooldownEntry(
            resource_type=resource_type,
            resource_name=resource_name,
            action_type=action_type,
            expires_at=expires_at,
            metadata=metadata,
        )
        self.session.add(entry)
        await self.session.flush()
        await self.session.refresh(entry)

        logger.debug(
            "Created cooldown entry",
            resource_type=resource_type,
            resource_name=resource_name,
            action_type=action_type.value,
            expires_at=expires_at.isoformat(),
        )
        return entry

    async def is_in_cooldown(
        self,
        resource_type: str,
        resource_name: str,
        action_type: ActionType,
    ) -> bool:
        """Check if a resource/action is in cooldown.

        Args:
            resource_type: Type of resource.
            resource_name: Name of the resource.
            action_type: Type of action.

        Returns:
            True if in cooldown, False otherwise.
        """
        now = datetime.now(timezone.utc)
        query = select(CooldownEntry).where(
            and_(
                CooldownEntry.resource_type == resource_type,
                CooldownEntry.resource_name == resource_name,
                CooldownEntry.action_type == action_type,
                CooldownEntry.expires_at > now,
            )
        )
        result = await self.session.execute(query)
        return result.scalar_one_or_none() is not None

    async def get_cooldown(
        self,
        resource_type: str,
        resource_name: str,
        action_type: ActionType,
    ) -> CooldownEntry | None:
        """Get active cooldown entry for a resource/action.

        Args:
            resource_type: Type of resource.
            resource_name: Name of the resource.
            action_type: Type of action.

        Returns:
            CooldownEntry if in cooldown, None otherwise.
        """
        now = datetime.now(timezone.utc)
        query = select(CooldownEntry).where(
            and_(
                CooldownEntry.resource_type == resource_type,
                CooldownEntry.resource_name == resource_name,
                CooldownEntry.action_type == action_type,
                CooldownEntry.expires_at > now,
            )
        )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def cleanup_expired(self) -> int:
        """Remove all expired cooldown entries.

        Returns:
            Number of entries removed.
        """
        now = datetime.now(timezone.utc)
        stmt = delete(CooldownEntry).where(CooldownEntry.expires_at <= now)
        result = await self.session.execute(stmt)
        count = result.rowcount or 0

        if count > 0:
            logger.info("Cleaned up expired cooldown entries", count=count)

        return count

    async def remove(
        self,
        resource_type: str,
        resource_name: str,
        action_type: ActionType,
    ) -> bool:
        """Remove a specific cooldown entry.

        Args:
            resource_type: Type of resource.
            resource_name: Name of the resource.
            action_type: Type of action.

        Returns:
            True if entry was removed, False if not found.
        """
        stmt = delete(CooldownEntry).where(
            and_(
                CooldownEntry.resource_type == resource_type,
                CooldownEntry.resource_name == resource_name,
                CooldownEntry.action_type == action_type,
            )
        )
        result = await self.session.execute(stmt)
        return (result.rowcount or 0) > 0
