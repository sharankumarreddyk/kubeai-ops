"""AlertManager webhook handling and alert ingestion."""

import asyncio
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import Settings, get_settings
from .models import (
    Alert,
    AlertGroup,
    AlertSeverity,
    AlertStatus,
    Incident,
    IncidentPriority,
    IncidentStatus,
)
from .utils import get_logger

logger = get_logger(__name__)


class AlertIngester:
    """Handles AlertManager webhook payloads and creates incidents."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize the alert ingester.

        Args:
            settings: Application settings (uses default if not provided)
        """
        self.settings = settings or get_settings()

        # Alert tracking
        self._alerts: dict[str, Alert] = {}  # fingerprint -> Alert
        self._alert_last_seen: dict[str, datetime] = {}  # fingerprint -> timestamp
        self._alert_count: dict[str, int] = {}  # fingerprint -> occurrence count

        # Incident tracking
        self._incidents: dict[str, Incident] = {}  # incident_id -> Incident
        self._alert_to_incident: dict[str, str] = {}  # fingerprint -> incident_id

        # Correlation tracking
        self._service_alerts: dict[str, set[str]] = defaultdict(set)  # service -> fingerprints
        self._correlation_groups: dict[str, set[str]] = defaultdict(set)  # group_key -> fingerprints

        # Locks for thread safety
        self._lock = asyncio.Lock()

    async def process_alertmanager_webhook(
        self, payload: dict[str, Any]
    ) -> list[Incident]:
        """Process an AlertManager webhook payload.

        Args:
            payload: AlertManager webhook JSON payload

        Returns:
            List of incidents created or updated
        """
        logger.info(
            "Processing AlertManager webhook",
            receiver=payload.get("receiver"),
            status=payload.get("status"),
            alert_count=len(payload.get("alerts", [])),
        )

        try:
            alert_group = AlertGroup.from_alertmanager_webhook(payload)
            return await self._process_alert_group(alert_group)
        except Exception as e:
            logger.error(
                "Failed to process AlertManager webhook",
                error=str(e),
                payload_keys=list(payload.keys()),
            )
            raise

    async def process_prometheus_alert(
        self, alert_data: dict[str, Any]
    ) -> Incident | None:
        """Process a direct Prometheus alert.

        Args:
            alert_data: Prometheus alert data

        Returns:
            Incident if created or updated
        """
        logger.info(
            "Processing Prometheus alert",
            alert_name=alert_data.get("labels", {}).get("alertname"),
        )

        try:
            alert = Alert.from_alertmanager(alert_data)
            return await self._process_single_alert(alert)
        except Exception as e:
            logger.error(
                "Failed to process Prometheus alert",
                error=str(e),
            )
            raise

    async def _process_alert_group(self, alert_group: AlertGroup) -> list[Incident]:
        """Process an alert group and create/update incidents.

        Args:
            alert_group: Parsed alert group

        Returns:
            List of affected incidents
        """
        affected_incidents: list[Incident] = []

        async with self._lock:
            for alert in alert_group.alerts:
                # Deduplicate
                if self._is_duplicate(alert):
                    logger.debug(
                        "Skipping duplicate alert",
                        fingerprint=alert.fingerprint,
                        name=alert.name,
                    )
                    continue

                # Track alert
                self._track_alert(alert)

                # Handle based on status
                if alert.status == AlertStatus.RESOLVED:
                    incident = await self._handle_resolved_alert(alert)
                else:
                    incident = await self._handle_firing_alert(alert, alert_group)

                if incident and incident not in affected_incidents:
                    affected_incidents.append(incident)

        return affected_incidents

    async def _process_single_alert(self, alert: Alert) -> Incident | None:
        """Process a single alert.

        Args:
            alert: Alert to process

        Returns:
            Affected incident if any
        """
        async with self._lock:
            if self._is_duplicate(alert):
                return None

            self._track_alert(alert)

            if alert.status == AlertStatus.RESOLVED:
                return await self._handle_resolved_alert(alert)
            return await self._handle_firing_alert(alert)

    def _is_duplicate(self, alert: Alert) -> bool:
        """Check if alert is a duplicate within the deduplication window.

        Args:
            alert: Alert to check

        Returns:
            True if duplicate
        """
        last_seen = self._alert_last_seen.get(alert.fingerprint)
        if not last_seen:
            return False

        # Check if this is a status change (e.g., firing -> resolved)
        existing_alert = self._alerts.get(alert.fingerprint)
        if existing_alert and existing_alert.status != alert.status:
            # Status change is not a duplicate
            return False

        window = timedelta(seconds=self.settings.alert_dedup_window_seconds)
        return datetime.now(timezone.utc) - last_seen < window

    def _track_alert(self, alert: Alert) -> None:
        """Track alert for deduplication and correlation.

        Args:
            alert: Alert to track
        """
        self._alerts[alert.fingerprint] = alert
        self._alert_last_seen[alert.fingerprint] = datetime.now(timezone.utc)
        self._alert_count[alert.fingerprint] = (
            self._alert_count.get(alert.fingerprint, 0) + 1
        )

        # Track by service for correlation
        if alert.service:
            self._service_alerts[alert.service].add(alert.fingerprint)

    async def _handle_firing_alert(
        self,
        alert: Alert,
        alert_group: AlertGroup | None = None,
    ) -> Incident:
        """Handle a firing alert by creating or updating incident.

        Args:
            alert: Firing alert
            alert_group: Optional alert group context

        Returns:
            Created or updated incident
        """
        # Check if alert already in an incident
        if alert.fingerprint in self._alert_to_incident:
            incident_id = self._alert_to_incident[alert.fingerprint]
            incident = self._incidents.get(incident_id)
            if incident and incident.status != IncidentStatus.RESOLVED:
                logger.debug(
                    "Alert already in active incident",
                    fingerprint=alert.fingerprint,
                    incident_id=incident_id,
                )
                return incident

        # Try to correlate with existing incident
        incident = await self._find_correlated_incident(alert)

        if incident:
            # Add alert to existing incident
            added = incident.add_alert(alert)
            if added:
                self._alert_to_incident[alert.fingerprint] = incident.id
                logger.info(
                    "Added alert to existing incident",
                    fingerprint=alert.fingerprint,
                    incident_id=incident.id,
                )
        else:
            # Create new incident
            incident = self._create_incident(alert, alert_group)
            self._incidents[incident.id] = incident
            self._alert_to_incident[alert.fingerprint] = incident.id
            logger.info(
                "Created new incident",
                incident_id=incident.id,
                title=incident.title,
                priority=incident.priority.value,
            )

        return incident

    async def _handle_resolved_alert(self, alert: Alert) -> Incident | None:
        """Handle a resolved alert.

        Args:
            alert: Resolved alert

        Returns:
            Updated incident if any
        """
        incident_id = self._alert_to_incident.get(alert.fingerprint)
        if not incident_id:
            logger.debug(
                "Resolved alert not in any incident",
                fingerprint=alert.fingerprint,
            )
            return None

        incident = self._incidents.get(incident_id)
        if not incident:
            return None

        incident.mark_alert_resolved(alert.fingerprint)
        logger.info(
            "Marked alert resolved in incident",
            fingerprint=alert.fingerprint,
            incident_id=incident_id,
            incident_status=incident.status.value,
        )

        return incident

    async def _find_correlated_incident(self, alert: Alert) -> Incident | None:
        """Find an existing incident to correlate the alert with.

        Correlation criteria:
        - Same service
        - Within correlation time window
        - Not resolved

        Args:
            alert: Alert to correlate

        Returns:
            Correlated incident if found
        """
        correlation_window = timedelta(
            seconds=self.settings.incident_correlation_window_seconds
        )
        now = datetime.now(timezone.utc)

        for incident in self._incidents.values():
            # Skip resolved incidents
            if incident.status == IncidentStatus.RESOLVED:
                continue

            # Check time window
            if now - incident.created_at > correlation_window:
                continue

            # Check service correlation
            if alert.service and alert.service in incident.affected_services:
                return incident

            # Check namespace correlation
            if alert.namespace and alert.namespace in incident.affected_namespaces:
                return incident

            # Check label-based correlation
            for existing_alert in incident.alerts:
                if self._alerts_correlate(alert, existing_alert):
                    return incident

        return None

    def _alerts_correlate(self, alert1: Alert, alert2: Alert) -> bool:
        """Check if two alerts should be correlated.

        Args:
            alert1: First alert
            alert2: Second alert

        Returns:
            True if alerts should be correlated
        """
        # Same service
        if alert1.service and alert1.service == alert2.service:
            return True

        # Same namespace and related names
        if alert1.namespace and alert1.namespace == alert2.namespace:
            # Check for common patterns
            common_labels = {"job", "team", "app", "component"}
            for label in common_labels:
                if (
                    alert1.labels.get(label)
                    and alert1.labels.get(label) == alert2.labels.get(label)
                ):
                    return True

        return False

    def _create_incident(
        self,
        alert: Alert,
        alert_group: AlertGroup | None = None,
    ) -> Incident:
        """Create a new incident from an alert.

        Args:
            alert: Initial alert
            alert_group: Optional alert group context

        Returns:
            New incident
        """
        # Generate title
        title = self._generate_incident_title(alert)

        # Generate description
        description = self._generate_incident_description(alert, alert_group)

        # Calculate initial priority
        priority = self._calculate_priority(alert, alert_group)

        incident = Incident(
            title=title,
            description=description,
            priority=priority,
            status=IncidentStatus.OPEN,
        )

        # Add the initial alert
        incident.add_alert(alert)

        return incident

    def _generate_incident_title(self, alert: Alert) -> str:
        """Generate incident title from alert.

        Args:
            alert: Alert to generate title from

        Returns:
            Incident title
        """
        service = alert.service or "Unknown Service"
        severity = alert.severity.value.upper()
        return f"[{severity}] {alert.name} - {service}"

    def _generate_incident_description(
        self,
        alert: Alert,
        alert_group: AlertGroup | None = None,
    ) -> str:
        """Generate incident description from alert.

        Args:
            alert: Alert to generate description from
            alert_group: Optional alert group context

        Returns:
            Incident description
        """
        parts = [alert.get_summary()]

        if alert.namespace:
            parts.append(f"Namespace: {alert.namespace}")
        if alert.pod:
            parts.append(f"Pod: {alert.pod}")
        if alert.node:
            parts.append(f"Node: {alert.node}")

        if alert.runbook_url:
            parts.append(f"Runbook: {alert.runbook_url}")

        return "\n".join(parts)

    def _calculate_priority(
        self,
        alert: Alert,
        alert_group: AlertGroup | None = None,
    ) -> IncidentPriority:
        """Calculate incident priority based on alert context.

        Args:
            alert: Primary alert
            alert_group: Optional alert group context

        Returns:
            Calculated priority
        """
        severity = alert.severity
        affected_services = 1

        # Count affected services from group
        if alert_group:
            affected_services = len(alert_group.get_affected_services())

        # Check if production
        is_production = (
            "prod" in (alert.namespace or "").lower()
            or alert.labels.get("env") == "production"
            or alert.labels.get("environment") == "production"
        )

        return IncidentPriority.from_severity_and_impact(
            severity, affected_services, is_production
        )

    # Public query methods

    def get_incident(self, incident_id: str) -> Incident | None:
        """Get an incident by ID.

        Args:
            incident_id: Incident ID

        Returns:
            Incident if found
        """
        return self._incidents.get(incident_id)

    def get_all_incidents(
        self,
        status: IncidentStatus | None = None,
        limit: int = 100,
    ) -> list[Incident]:
        """Get all incidents, optionally filtered by status.

        Args:
            status: Optional status filter
            limit: Maximum number of incidents to return

        Returns:
            List of incidents
        """
        incidents = list(self._incidents.values())

        if status:
            incidents = [i for i in incidents if i.status == status]

        # Sort by created_at descending
        incidents.sort(key=lambda i: i.created_at, reverse=True)

        return incidents[:limit]

    def get_open_incidents(self) -> list[Incident]:
        """Get all non-resolved incidents.

        Returns:
            List of open incidents
        """
        return [
            i
            for i in self._incidents.values()
            if i.status != IncidentStatus.RESOLVED
        ]

    def get_alert(self, fingerprint: str) -> Alert | None:
        """Get an alert by fingerprint.

        Args:
            fingerprint: Alert fingerprint

        Returns:
            Alert if found
        """
        return self._alerts.get(fingerprint)

    async def resolve_incident(
        self,
        incident_id: str,
        resolution: str | None = None,
        actor: str = "manual",
    ) -> Incident | None:
        """Manually resolve an incident.

        Args:
            incident_id: Incident ID
            resolution: Optional resolution description
            actor: Who resolved the incident

        Returns:
            Resolved incident if found
        """
        async with self._lock:
            incident = self._incidents.get(incident_id)
            if not incident:
                return None

            incident.update_status(IncidentStatus.RESOLVED, actor)

            if resolution:
                incident.set_remediation(resolution, actor)

            logger.info(
                "Incident manually resolved",
                incident_id=incident_id,
                actor=actor,
            )

            return incident

    async def cleanup_stale_alerts(self) -> int:
        """Remove alerts that haven't been seen recently.

        Returns:
            Number of alerts cleaned up
        """
        async with self._lock:
            stale_threshold = datetime.now(timezone.utc) - timedelta(hours=24)
            stale_fingerprints = [
                fp
                for fp, last_seen in self._alert_last_seen.items()
                if last_seen < stale_threshold
            ]

            for fp in stale_fingerprints:
                self._alerts.pop(fp, None)
                self._alert_last_seen.pop(fp, None)
                self._alert_count.pop(fp, None)

            logger.info(
                "Cleaned up stale alerts",
                count=len(stale_fingerprints),
            )

            return len(stale_fingerprints)

    def get_stats(self) -> dict[str, Any]:
        """Get ingester statistics.

        Returns:
            Statistics dict
        """
        return {
            "total_alerts": len(self._alerts),
            "total_incidents": len(self._incidents),
            "open_incidents": len(self.get_open_incidents()),
            "alerts_by_service": {
                service: len(fps) for service, fps in self._service_alerts.items()
            },
        }
