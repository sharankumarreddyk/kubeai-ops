"""Alert data models for AlertManager integration."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AlertStatus(str, Enum):
    """Status of an alert."""

    FIRING = "firing"
    RESOLVED = "resolved"


class AlertSeverity(str, Enum):
    """Severity level of an alert."""

    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"

    @classmethod
    def from_string(cls, value: str) -> "AlertSeverity":
        """Parse severity from string, defaulting to INFO."""
        try:
            return cls(value.lower())
        except ValueError:
            return cls.INFO

    def to_priority_weight(self) -> int:
        """Convert severity to numeric weight for priority calculation."""
        weights = {
            AlertSeverity.CRITICAL: 100,
            AlertSeverity.WARNING: 50,
            AlertSeverity.INFO: 10,
        }
        return weights.get(self, 10)


class Alert(BaseModel):
    """Individual alert from AlertManager or Prometheus."""

    fingerprint: str = Field(..., description="Unique identifier for alert deduplication")
    name: str = Field(..., description="Name of the alert rule")
    labels: dict[str, str] = Field(default_factory=dict, description="Alert labels")
    annotations: dict[str, str] = Field(
        default_factory=dict, description="Alert annotations"
    )
    severity: AlertSeverity = Field(
        default=AlertSeverity.INFO, description="Alert severity level"
    )
    status: AlertStatus = Field(
        default=AlertStatus.FIRING, description="Current alert status"
    )
    starts_at: datetime = Field(..., description="When the alert started firing")
    ends_at: datetime | None = Field(
        default=None, description="When the alert was resolved"
    )
    generator_url: str | None = Field(
        default=None, description="URL to the alert generator (Prometheus)"
    )
    runbook_url: str | None = Field(
        default=None, description="URL to the runbook for this alert"
    )

    # Enrichment fields
    service: str | None = Field(default=None, description="Affected service name")
    namespace: str | None = Field(default=None, description="Kubernetes namespace")
    pod: str | None = Field(default=None, description="Affected pod name")
    node: str | None = Field(default=None, description="Affected node name")

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    @classmethod
    def from_alertmanager(cls, alert_data: dict[str, Any]) -> "Alert":
        """Create an Alert from AlertManager webhook payload.

        Args:
            alert_data: Single alert from AlertManager webhook

        Returns:
            Alert instance
        """
        labels = alert_data.get("labels", {})
        annotations = alert_data.get("annotations", {})

        # Parse timestamps
        starts_at = datetime.fromisoformat(
            alert_data["startsAt"].replace("Z", "+00:00")
        )
        ends_at_str = alert_data.get("endsAt")
        ends_at = None
        if ends_at_str and ends_at_str != "0001-01-01T00:00:00Z":
            ends_at = datetime.fromisoformat(ends_at_str.replace("Z", "+00:00"))

        # Extract severity from labels
        severity = AlertSeverity.from_string(labels.get("severity", "info"))

        # Extract service context from labels
        service = labels.get("service") or labels.get("job")
        namespace = labels.get("namespace")
        pod = labels.get("pod")
        node = labels.get("node") or labels.get("instance")

        return cls(
            fingerprint=alert_data.get("fingerprint", ""),
            name=labels.get("alertname", "Unknown"),
            labels=labels,
            annotations=annotations,
            severity=severity,
            status=AlertStatus(alert_data.get("status", "firing")),
            starts_at=starts_at,
            ends_at=ends_at,
            generator_url=alert_data.get("generatorURL"),
            runbook_url=annotations.get("runbook_url"),
            service=service,
            namespace=namespace,
            pod=pod,
            node=node,
        )

    def is_resolved(self) -> bool:
        """Check if the alert has been resolved."""
        return self.status == AlertStatus.RESOLVED

    def matches_labels(self, label_filter: dict[str, str]) -> bool:
        """Check if alert matches given label filter."""
        return all(
            self.labels.get(key) == value for key, value in label_filter.items()
        )

    def get_summary(self) -> str:
        """Get alert summary from annotations."""
        return self.annotations.get(
            "summary", self.annotations.get("description", self.name)
        )


class AlertGroup(BaseModel):
    """Group of related alerts from AlertManager."""

    receiver: str = Field(..., description="AlertManager receiver name")
    status: AlertStatus = Field(..., description="Group status")
    group_labels: dict[str, str] = Field(
        default_factory=dict, description="Labels used for grouping"
    )
    common_labels: dict[str, str] = Field(
        default_factory=dict, description="Labels common to all alerts"
    )
    common_annotations: dict[str, str] = Field(
        default_factory=dict, description="Annotations common to all alerts"
    )
    alerts: list[Alert] = Field(default_factory=list, description="Alerts in this group")
    group_key: str = Field(default="", description="Unique key for this group")
    truncated_alerts: int = Field(
        default=0, description="Number of truncated alerts"
    )
    external_url: str | None = Field(
        default=None, description="AlertManager external URL"
    )

    @classmethod
    def from_alertmanager_webhook(cls, payload: dict[str, Any]) -> "AlertGroup":
        """Create an AlertGroup from AlertManager webhook payload.

        Args:
            payload: Full AlertManager webhook payload

        Returns:
            AlertGroup instance
        """
        alerts = [
            Alert.from_alertmanager(alert_data)
            for alert_data in payload.get("alerts", [])
        ]

        return cls(
            receiver=payload.get("receiver", ""),
            status=AlertStatus(payload.get("status", "firing")),
            group_labels=payload.get("groupLabels", {}),
            common_labels=payload.get("commonLabels", {}),
            common_annotations=payload.get("commonAnnotations", {}),
            alerts=alerts,
            group_key=payload.get("groupKey", ""),
            truncated_alerts=payload.get("truncatedAlerts", 0),
            external_url=payload.get("externalURL"),
        )

    def get_severity(self) -> AlertSeverity:
        """Get the highest severity from all alerts in the group."""
        if not self.alerts:
            return AlertSeverity.INFO

        severity_order = [AlertSeverity.CRITICAL, AlertSeverity.WARNING, AlertSeverity.INFO]
        for severity in severity_order:
            if any(alert.severity == severity for alert in self.alerts):
                return severity
        return AlertSeverity.INFO

    def get_firing_alerts(self) -> list[Alert]:
        """Get only the firing alerts in this group."""
        return [alert for alert in self.alerts if alert.status == AlertStatus.FIRING]

    def get_affected_services(self) -> set[str]:
        """Get unique set of affected services."""
        return {alert.service for alert in self.alerts if alert.service}
