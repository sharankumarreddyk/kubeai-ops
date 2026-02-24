"""Incident tracking models for the AI incident agent."""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from .alert import Alert, AlertSeverity


class IncidentStatus(str, Enum):
    """Status of an incident through its lifecycle."""

    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATING = "mitigating"
    RESOLVED = "resolved"


class IncidentPriority(str, Enum):
    """Priority level of an incident."""

    P1 = "P1"  # Critical - immediate response required
    P2 = "P2"  # High - response within 1 hour
    P3 = "P3"  # Medium - response within 4 hours
    P4 = "P4"  # Low - response within 24 hours

    @classmethod
    def from_severity_and_impact(
        cls,
        severity: AlertSeverity,
        affected_services: int = 1,
        is_production: bool = True,
    ) -> "IncidentPriority":
        """Calculate priority based on severity and impact.

        Args:
            severity: Alert severity level
            affected_services: Number of affected services
            is_production: Whether the incident affects production

        Returns:
            Calculated incident priority
        """
        if severity == AlertSeverity.CRITICAL:
            if is_production and affected_services >= 2:
                return cls.P1
            return cls.P2

        if severity == AlertSeverity.WARNING:
            if is_production and affected_services >= 3:
                return cls.P2
            return cls.P3

        return cls.P4

    def response_time_minutes(self) -> int:
        """Get expected response time in minutes."""
        times = {
            IncidentPriority.P1: 5,
            IncidentPriority.P2: 60,
            IncidentPriority.P3: 240,
            IncidentPriority.P4: 1440,
        }
        return times.get(self, 1440)


class IncidentEventType(str, Enum):
    """Type of incident timeline event."""

    CREATED = "created"
    ALERT_ADDED = "alert_added"
    ALERT_RESOLVED = "alert_resolved"
    STATUS_CHANGED = "status_changed"
    PRIORITY_CHANGED = "priority_changed"
    ROOT_CAUSE_IDENTIFIED = "root_cause_identified"
    REMEDIATION_STARTED = "remediation_started"
    REMEDIATION_COMPLETED = "remediation_completed"
    MANUAL_UPDATE = "manual_update"
    LOG_CORRELATION = "log_correlation"
    AI_ANALYSIS = "ai_analysis"
    RESOLVED = "resolved"


class IncidentEvent(BaseModel):
    """Event in an incident timeline."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    event_type: IncidentEventType
    description: str
    details: dict[str, Any] = Field(default_factory=dict)
    actor: str = Field(
        default="system", description="Who/what triggered this event"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class Incident(BaseModel):
    """Incident tracking model aggregating alerts and analysis."""

    id: str = Field(default_factory=lambda: f"inc-{uuid.uuid4().hex[:8]}")
    title: str = Field(..., description="Brief incident title")
    description: str = Field(default="", description="Detailed incident description")

    # Alert tracking
    alerts: list[Alert] = Field(
        default_factory=list, description="Alerts associated with this incident"
    )
    alert_fingerprints: set[str] = Field(
        default_factory=set, description="Set of alert fingerprints for deduplication"
    )

    # Status and priority
    priority: IncidentPriority = Field(
        default=IncidentPriority.P3, description="Incident priority"
    )
    status: IncidentStatus = Field(
        default=IncidentStatus.OPEN, description="Current incident status"
    )

    # Timestamps
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    resolved_at: datetime | None = Field(
        default=None, description="When the incident was resolved"
    )

    # Analysis results
    root_cause: str | None = Field(
        default=None, description="Identified root cause"
    )
    remediation_action: str | None = Field(
        default=None, description="Recommended or taken remediation action"
    )

    # Timeline
    timeline: list[IncidentEvent] = Field(
        default_factory=list, description="Incident event timeline"
    )

    # Context
    affected_services: set[str] = Field(
        default_factory=set, description="Services affected by this incident"
    )
    affected_namespaces: set[str] = Field(
        default_factory=set, description="Kubernetes namespaces affected"
    )
    log_findings: list[str] = Field(
        default_factory=list, description="Key findings from log correlation"
    )
    trace_ids: set[str] = Field(
        default_factory=set, description="Correlated trace IDs"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {
            datetime: lambda v: v.isoformat(),
            set: list,
        }

    def add_alert(self, alert: Alert) -> bool:
        """Add an alert to the incident if not already present.

        Args:
            alert: Alert to add

        Returns:
            True if alert was added, False if duplicate
        """
        if alert.fingerprint in self.alert_fingerprints:
            return False

        self.alerts.append(alert)
        self.alert_fingerprints.add(alert.fingerprint)
        self.updated_at = datetime.now(timezone.utc)

        # Update affected services
        if alert.service:
            self.affected_services.add(alert.service)
        if alert.namespace:
            self.affected_namespaces.add(alert.namespace)

        # Add timeline event
        self.add_event(
            IncidentEventType.ALERT_ADDED,
            f"Alert '{alert.name}' added to incident",
            {"alert_fingerprint": alert.fingerprint, "severity": alert.severity.value},
        )

        # Recalculate priority
        self._recalculate_priority()

        return True

    def mark_alert_resolved(self, fingerprint: str) -> bool:
        """Mark an alert as resolved.

        Args:
            fingerprint: Alert fingerprint to resolve

        Returns:
            True if alert was found and marked resolved
        """
        for alert in self.alerts:
            if alert.fingerprint == fingerprint:
                alert.status = alert.status.RESOLVED
                alert.ends_at = datetime.now(timezone.utc)
                self.updated_at = datetime.now(timezone.utc)

                self.add_event(
                    IncidentEventType.ALERT_RESOLVED,
                    f"Alert '{alert.name}' resolved",
                    {"alert_fingerprint": fingerprint},
                )

                # Check if all alerts resolved
                if self._all_alerts_resolved():
                    self.status = IncidentStatus.RESOLVED
                    self.resolved_at = datetime.now(timezone.utc)
                    self.add_event(
                        IncidentEventType.RESOLVED,
                        "All alerts resolved - incident auto-resolved",
                    )

                return True
        return False

    def update_status(self, new_status: IncidentStatus, actor: str = "system") -> None:
        """Update incident status with timeline entry.

        Args:
            new_status: New status to set
            actor: Who/what is making the change
        """
        old_status = self.status
        self.status = new_status
        self.updated_at = datetime.now(timezone.utc)

        if new_status == IncidentStatus.RESOLVED:
            self.resolved_at = datetime.now(timezone.utc)

        self.add_event(
            IncidentEventType.STATUS_CHANGED,
            f"Status changed from {old_status.value} to {new_status.value}",
            {"old_status": old_status.value, "new_status": new_status.value},
            actor=actor,
        )

    def set_root_cause(self, root_cause: str, actor: str = "ai-agent") -> None:
        """Set the identified root cause.

        Args:
            root_cause: Root cause description
            actor: Who identified the root cause
        """
        self.root_cause = root_cause
        self.updated_at = datetime.now(timezone.utc)

        self.add_event(
            IncidentEventType.ROOT_CAUSE_IDENTIFIED,
            f"Root cause identified: {root_cause[:100]}...",
            {"root_cause": root_cause},
            actor=actor,
        )

    def set_remediation(self, action: str, actor: str = "ai-agent") -> None:
        """Set the remediation action.

        Args:
            action: Remediation action description
            actor: Who recommended/took the action
        """
        self.remediation_action = action
        self.updated_at = datetime.now(timezone.utc)

        self.add_event(
            IncidentEventType.REMEDIATION_STARTED,
            f"Remediation action: {action[:100]}...",
            {"remediation": action},
            actor=actor,
        )

    def add_event(
        self,
        event_type: IncidentEventType,
        description: str,
        details: dict[str, Any] | None = None,
        actor: str = "system",
    ) -> IncidentEvent:
        """Add an event to the incident timeline.

        Args:
            event_type: Type of event
            description: Event description
            details: Additional event details
            actor: Who/what triggered the event

        Returns:
            The created event
        """
        event = IncidentEvent(
            event_type=event_type,
            description=description,
            details=details or {},
            actor=actor,
        )
        self.timeline.append(event)
        return event

    def add_log_finding(self, finding: str) -> None:
        """Add a log correlation finding.

        Args:
            finding: Log finding description
        """
        self.log_findings.append(finding)
        self.updated_at = datetime.now(timezone.utc)

    def add_trace_id(self, trace_id: str) -> None:
        """Add a correlated trace ID.

        Args:
            trace_id: Trace ID to add
        """
        self.trace_ids.add(trace_id)
        self.updated_at = datetime.now(timezone.utc)

    def _recalculate_priority(self) -> None:
        """Recalculate incident priority based on alerts."""
        if not self.alerts:
            return

        # Get highest severity
        severities = [alert.severity for alert in self.alerts]
        highest_severity = AlertSeverity.INFO
        for sev in [AlertSeverity.CRITICAL, AlertSeverity.WARNING]:
            if sev in severities:
                highest_severity = sev
                break

        # Check if production (look for prod namespace or env label)
        is_production = any(
            "prod" in (alert.namespace or "").lower()
            or alert.labels.get("env") == "production"
            for alert in self.alerts
        )

        old_priority = self.priority
        self.priority = IncidentPriority.from_severity_and_impact(
            highest_severity,
            len(self.affected_services),
            is_production,
        )

        if old_priority != self.priority:
            self.add_event(
                IncidentEventType.PRIORITY_CHANGED,
                f"Priority changed from {old_priority.value} to {self.priority.value}",
                {"old_priority": old_priority.value, "new_priority": self.priority.value},
            )

    def _all_alerts_resolved(self) -> bool:
        """Check if all alerts in the incident are resolved."""
        return all(alert.is_resolved() for alert in self.alerts)

    def get_duration_seconds(self) -> float:
        """Get incident duration in seconds."""
        end_time = self.resolved_at or datetime.now(timezone.utc)
        return (end_time - self.created_at).total_seconds()

    def to_summary(self) -> dict[str, Any]:
        """Get a summary of the incident for API responses."""
        return {
            "id": self.id,
            "title": self.title,
            "priority": self.priority.value,
            "status": self.status.value,
            "alert_count": len(self.alerts),
            "affected_services": list(self.affected_services),
            "created_at": self.created_at.isoformat(),
            "duration_seconds": self.get_duration_seconds(),
            "has_root_cause": self.root_cause is not None,
            "has_remediation": self.remediation_action is not None,
        }
