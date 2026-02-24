"""SQLAlchemy models for AI Incident Agent database."""

import enum
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models."""

    pass


def generate_uuid() -> str:
    """Generate a UUID string."""
    return str(uuid.uuid4())


def utc_now() -> datetime:
    """Get current UTC datetime."""
    return datetime.now(timezone.utc)


class IncidentPriority(str, enum.Enum):
    """Priority levels for incidents."""

    P1 = "P1"  # Critical - immediate response required
    P2 = "P2"  # High - response within 1 hour
    P3 = "P3"  # Medium - response within 4 hours
    P4 = "P4"  # Low - response within 24 hours
    P5 = "P5"  # Informational - no immediate response


class IncidentStatus(str, enum.Enum):
    """Status of an incident."""

    OPEN = "open"
    INVESTIGATING = "investigating"
    IDENTIFIED = "identified"
    MITIGATING = "mitigating"
    RESOLVED = "resolved"
    CLOSED = "closed"


class AlertStatus(str, enum.Enum):
    """Status of an alert."""

    FIRING = "firing"
    RESOLVED = "resolved"
    SUPPRESSED = "suppressed"
    ACKNOWLEDGED = "acknowledged"


class AlertSeverity(str, enum.Enum):
    """Severity level of an alert."""

    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class EventType(str, enum.Enum):
    """Types of incident events."""

    CREATED = "created"
    ALERT_ADDED = "alert_added"
    ALERT_RESOLVED = "alert_resolved"
    ANALYSIS_STARTED = "analysis_started"
    ANALYSIS_COMPLETED = "analysis_completed"
    ROOT_CAUSE_IDENTIFIED = "root_cause_identified"
    REMEDIATION_PROPOSED = "remediation_proposed"
    REMEDIATION_APPROVED = "remediation_approved"
    REMEDIATION_EXECUTED = "remediation_executed"
    REMEDIATION_FAILED = "remediation_failed"
    STATUS_CHANGED = "status_changed"
    PRIORITY_CHANGED = "priority_changed"
    NOTE_ADDED = "note_added"
    NOTIFICATION_SENT = "notification_sent"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    CLOSED = "closed"


class RemediationStatus(str, enum.Enum):
    """Status of a remediation action."""

    PENDING = "pending"
    APPROVED = "approved"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    ROLLED_BACK = "rolled_back"


class ActionType(str, enum.Enum):
    """Types of remediation actions."""

    RESTART_POD = "restart_pod"
    SCALE_DEPLOYMENT = "scale_deployment"
    ROLLBACK_DEPLOYMENT = "rollback_deployment"
    CORDON_NODE = "cordon_node"
    DRAIN_NODE = "drain_node"
    APPLY_CONFIG = "apply_config"
    EXECUTE_RUNBOOK = "execute_runbook"
    NOTIFY = "notify"
    CUSTOM = "custom"


class Incident(Base):
    """Incident model representing a detected issue."""

    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_uuid,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[IncidentPriority] = mapped_column(
        Enum(IncidentPriority),
        default=IncidentPriority.P3,
        nullable=False,
    )
    status: Mapped[IncidentStatus] = mapped_column(
        Enum(IncidentStatus),
        default=IncidentStatus.OPEN,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    remediation_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra_data: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSON, nullable=True
    )  # Renamed from 'metadata' to avoid SQLAlchemy reserved name conflict

    # Relationships
    alerts: Mapped[list["Alert"]] = relationship(
        "Alert",
        back_populates="incident",
        cascade="all, delete-orphan",
    )
    events: Mapped[list["IncidentEvent"]] = relationship(
        "IncidentEvent",
        back_populates="incident",
        cascade="all, delete-orphan",
        order_by="IncidentEvent.timestamp",
    )
    remediation_actions: Mapped[list["RemediationAction"]] = relationship(
        "RemediationAction",
        back_populates="incident",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_incidents_status", "status"),
        Index("ix_incidents_priority", "priority"),
        Index("ix_incidents_created_at", "created_at"),
        Index("ix_incidents_status_priority", "status", "priority"),
    )

    def __repr__(self) -> str:
        return f"<Incident(id={self.id}, title={self.title}, status={self.status})>"


class Alert(Base):
    """Alert model representing an individual alert from AlertManager."""

    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_uuid,
    )
    incident_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
    )
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity),
        default=AlertSeverity.INFO,
        nullable=False,
    )
    status: Mapped[AlertStatus] = mapped_column(
        Enum(AlertStatus),
        default=AlertStatus.FIRING,
        nullable=False,
    )
    labels: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)
    annotations: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)
    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    ends_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    # Relationship
    incident: Mapped[Incident | None] = relationship(
        "Incident",
        back_populates="alerts",
    )

    __table_args__ = (
        Index("ix_alerts_fingerprint", "fingerprint"),
        Index("ix_alerts_status", "status"),
        Index("ix_alerts_severity", "severity"),
        Index("ix_alerts_incident_id", "incident_id"),
        Index("ix_alerts_starts_at", "starts_at"),
        UniqueConstraint("fingerprint", "starts_at", name="uq_alert_fingerprint_time"),
    )

    def __repr__(self) -> str:
        return f"<Alert(id={self.id}, name={self.name}, status={self.status})>"


class IncidentEvent(Base):
    """Event model for tracking incident timeline."""

    __tablename__ = "incident_events"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_uuid,
    )
    incident_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[EventType] = mapped_column(
        Enum(EventType),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    extra_data: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSON, nullable=True
    )  # Renamed from 'metadata' to avoid SQLAlchemy reserved name conflict
    actor: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Relationship
    incident: Mapped[Incident] = relationship(
        "Incident",
        back_populates="events",
    )

    __table_args__ = (
        Index("ix_incident_events_incident_id", "incident_id"),
        Index("ix_incident_events_timestamp", "timestamp"),
        Index("ix_incident_events_event_type", "event_type"),
    )

    def __repr__(self) -> str:
        return f"<IncidentEvent(id={self.id}, type={self.event_type})>"


class RemediationAction(Base):
    """Remediation action model for tracking automated fixes."""

    __tablename__ = "remediation_actions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_uuid,
    )
    incident_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    action_type: Mapped[ActionType] = mapped_column(
        Enum(ActionType),
        nullable=False,
    )
    parameters: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[RemediationStatus] = mapped_column(
        Enum(RemediationStatus),
        default=RemediationStatus.PENDING,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    executed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    executed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Relationship
    incident: Mapped[Incident] = relationship(
        "Incident",
        back_populates="remediation_actions",
    )

    __table_args__ = (
        Index("ix_remediation_actions_incident_id", "incident_id"),
        Index("ix_remediation_actions_status", "status"),
        Index("ix_remediation_actions_action_type", "action_type"),
    )

    def __repr__(self) -> str:
        return f"<RemediationAction(id={self.id}, type={self.action_type}, status={self.status})>"


class CooldownEntry(Base):
    """Cooldown entry for rate-limiting remediation actions."""

    __tablename__ = "cooldown_entries"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_uuid,
    )
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_name: Mapped[str] = mapped_column(String(255), nullable=False)
    action_type: Mapped[ActionType] = mapped_column(
        Enum(ActionType),
        nullable=False,
    )
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    extra_data: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSON, nullable=True
    )  # Renamed from 'metadata' to avoid SQLAlchemy reserved name conflict

    __table_args__ = (
        Index("ix_cooldown_resource", "resource_type", "resource_name"),
        Index("ix_cooldown_action_type", "action_type"),
        Index("ix_cooldown_expires_at", "expires_at"),
        UniqueConstraint(
            "resource_type",
            "resource_name",
            "action_type",
            name="uq_cooldown_resource_action",
        ),
    )

    def __repr__(self) -> str:
        return f"<CooldownEntry(resource={self.resource_type}/{self.resource_name}, action={self.action_type})>"

    def is_expired(self) -> bool:
        """Check if the cooldown has expired."""
        return datetime.now(timezone.utc) >= self.expires_at
