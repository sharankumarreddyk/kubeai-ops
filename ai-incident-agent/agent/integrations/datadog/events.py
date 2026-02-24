"""Datadog events and monitors for incident tracking.

This module provides functionality to send events to Datadog for incident
tracking, create monitors programmatically, and add incident annotations
to dashboards.

Example usage:
    from agent.integrations.datadog import DatadogEventManager, DatadogConfig

    config = DatadogConfig()
    manager = DatadogEventManager(config)

    async with manager:
        # Send incident event
        event_id = await manager.send_incident_event(
            incident_id="inc-12345",
            title="High CPU Usage on API Gateway",
            severity="error",
        )

        # Create monitor for incident
        monitor_id = await manager.create_incident_monitor(
            name="API Gateway CPU",
            query="avg:kubernetes.cpu.usage.total{service:api-gateway} > 80",
        )
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

import structlog

from .client import DatadogClient, DatadogConfig, DatadogClientError

logger = structlog.get_logger(__name__)


class EventAlertType(str, Enum):
    """Datadog event alert types."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    SUCCESS = "success"
    USER_UPDATE = "user_update"
    RECOMMENDATION = "recommendation"
    SNAPSHOT = "snapshot"


class EventPriority(str, Enum):
    """Datadog event priorities."""

    NORMAL = "normal"
    LOW = "low"


class MonitorType(str, Enum):
    """Datadog monitor types."""

    METRIC_ALERT = "metric alert"
    SERVICE_CHECK = "service check"
    EVENT_ALERT = "event alert"
    QUERY_ALERT = "query alert"
    COMPOSITE = "composite"
    LOG_ALERT = "log alert"
    PROCESS_ALERT = "process alert"
    TRACE_ANALYTICS = "trace-analytics alert"
    RUM_ALERT = "rum alert"
    SLO_ALERT = "slo alert"
    EVENT_V2_ALERT = "event-v2 alert"
    AUDIT_ALERT = "audit alert"
    CI_PIPELINES_ALERT = "ci-pipelines alert"
    CI_TESTS_ALERT = "ci-tests alert"
    ERROR_TRACKING_ALERT = "error-tracking alert"


class MonitorThresholds(BaseModel):
    """Monitor threshold configuration.

    Attributes:
        critical: Critical threshold value
        warning: Warning threshold value
        ok: OK threshold value (for recovery)
        critical_recovery: Critical recovery threshold
        warning_recovery: Warning recovery threshold
    """

    critical: float | None = None
    warning: float | None = None
    ok: float | None = None
    critical_recovery: float | None = None
    warning_recovery: float | None = None


class MonitorOptions(BaseModel):
    """Monitor options configuration.

    Attributes:
        thresholds: Alert thresholds
        notify_no_data: Alert when no data is received
        no_data_timeframe: Minutes before no-data alert
        notify_audit: Send notifications for audit events
        timeout_h: Timeout in hours
        include_tags: Include triggering tags in alert
        require_full_window: Require full evaluation window
        new_host_delay: Delay for new hosts (seconds)
        evaluation_delay: Evaluation delay (seconds)
        escalation_message: Message for re-notification
        renotify_interval: Re-notification interval (minutes)
        renotify_statuses: Statuses to re-notify for
    """

    thresholds: MonitorThresholds | None = None
    notify_no_data: bool = False
    no_data_timeframe: int | None = None
    notify_audit: bool = False
    timeout_h: int | None = None
    include_tags: bool = True
    require_full_window: bool = False
    new_host_delay: int = 300
    evaluation_delay: int | None = None
    escalation_message: str | None = None
    renotify_interval: int | None = None
    renotify_statuses: list[str] | None = None


@dataclass
class DatadogEvent:
    """Represents a Datadog event.

    Attributes:
        id: Event ID from Datadog
        title: Event title
        text: Event description
        alert_type: Event type/severity
        priority: Event priority
        host: Associated host
        tags: Event tags
        aggregation_key: Key for aggregating events
        source_type_name: Source type
        date_happened: Event timestamp
    """

    id: int | None = None
    title: str = ""
    text: str = ""
    alert_type: EventAlertType = EventAlertType.INFO
    priority: EventPriority = EventPriority.NORMAL
    host: str | None = None
    tags: list[str] = field(default_factory=list)
    aggregation_key: str | None = None
    source_type_name: str = "ai-incident-agent"
    date_happened: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API request."""
        data: dict[str, Any] = {
            "title": self.title,
            "text": self.text,
            "alert_type": self.alert_type.value,
            "priority": self.priority.value,
            "source_type_name": self.source_type_name,
        }

        if self.host:
            data["host"] = self.host
        if self.tags:
            data["tags"] = self.tags
        if self.aggregation_key:
            data["aggregation_key"] = self.aggregation_key
        if self.date_happened:
            data["date_happened"] = int(self.date_happened.timestamp())

        return data


@dataclass
class DatadogMonitor:
    """Represents a Datadog monitor.

    Attributes:
        id: Monitor ID from Datadog
        name: Monitor name
        monitor_type: Type of monitor
        query: Monitor query
        message: Alert message
        tags: Monitor tags
        priority: Monitor priority (1-5)
        options: Monitor options
        created: Creation timestamp
        modified: Last modification timestamp
    """

    id: int | None = None
    name: str = ""
    monitor_type: MonitorType = MonitorType.METRIC_ALERT
    query: str = ""
    message: str = ""
    tags: list[str] = field(default_factory=list)
    priority: int | None = None
    options: MonitorOptions | None = None
    created: datetime | None = None
    modified: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API request."""
        data: dict[str, Any] = {
            "name": self.name,
            "type": self.monitor_type.value,
            "query": self.query,
            "message": self.message,
        }

        if self.tags:
            data["tags"] = self.tags
        if self.priority is not None:
            data["priority"] = self.priority
        if self.options:
            data["options"] = self.options.model_dump(exclude_none=True)

        return data


class IncidentEventBuilder:
    """Builder for incident-related Datadog events.

    Provides helper methods to construct events for various
    incident lifecycle stages.
    """

    @staticmethod
    def incident_created(
        incident_id: str,
        title: str,
        severity: str,
        affected_services: list[str] | None = None,
        namespace: str | None = None,
        description: str | None = None,
    ) -> DatadogEvent:
        """Build event for incident creation.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            severity: Incident severity
            affected_services: List of affected services
            namespace: Kubernetes namespace
            description: Incident description

        Returns:
            DatadogEvent for incident creation
        """
        tags = [
            f"incident_id:{incident_id}",
            f"severity:{severity}",
            "event_type:incident_created",
            "source:ai-incident-agent",
        ]

        if affected_services:
            for service in affected_services:
                tags.append(f"service:{service}")

        if namespace:
            tags.append(f"namespace:{namespace}")

        alert_type_map = {
            "critical": EventAlertType.ERROR,
            "high": EventAlertType.ERROR,
            "warning": EventAlertType.WARNING,
            "medium": EventAlertType.WARNING,
            "low": EventAlertType.INFO,
            "info": EventAlertType.INFO,
        }

        text = f"**Incident Created**: {title}\n\n"
        if description:
            text += f"{description}\n\n"
        if affected_services:
            text += f"**Affected Services**: {', '.join(affected_services)}\n"
        if namespace:
            text += f"**Namespace**: {namespace}\n"
        text += f"\n**Incident ID**: `{incident_id}`"

        return DatadogEvent(
            title=f"[INCIDENT] {title}",
            text=text,
            alert_type=alert_type_map.get(severity.lower(), EventAlertType.WARNING),
            priority=EventPriority.NORMAL,
            tags=tags,
            aggregation_key=f"incident-{incident_id}",
        )

    @staticmethod
    def incident_updated(
        incident_id: str,
        title: str,
        update_message: str,
        status: str | None = None,
    ) -> DatadogEvent:
        """Build event for incident update.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            update_message: Update message
            status: New incident status

        Returns:
            DatadogEvent for incident update
        """
        tags = [
            f"incident_id:{incident_id}",
            "event_type:incident_updated",
            "source:ai-incident-agent",
        ]

        if status:
            tags.append(f"status:{status}")

        text = f"**Incident Update**: {title}\n\n{update_message}"
        if status:
            text += f"\n\n**New Status**: {status}"

        return DatadogEvent(
            title=f"[INCIDENT UPDATE] {title}",
            text=text,
            alert_type=EventAlertType.USER_UPDATE,
            priority=EventPriority.NORMAL,
            tags=tags,
            aggregation_key=f"incident-{incident_id}",
        )

    @staticmethod
    def incident_resolved(
        incident_id: str,
        title: str,
        resolution_message: str,
        root_cause: str | None = None,
        duration_seconds: float | None = None,
    ) -> DatadogEvent:
        """Build event for incident resolution.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            resolution_message: Resolution details
            root_cause: Identified root cause
            duration_seconds: Incident duration

        Returns:
            DatadogEvent for incident resolution
        """
        tags = [
            f"incident_id:{incident_id}",
            "event_type:incident_resolved",
            "source:ai-incident-agent",
        ]

        text = f"**Incident Resolved**: {title}\n\n{resolution_message}"
        if root_cause:
            text += f"\n\n**Root Cause**: {root_cause}"
        if duration_seconds:
            hours = int(duration_seconds // 3600)
            minutes = int((duration_seconds % 3600) // 60)
            text += f"\n\n**Duration**: {hours}h {minutes}m"

        return DatadogEvent(
            title=f"[RESOLVED] {title}",
            text=text,
            alert_type=EventAlertType.SUCCESS,
            priority=EventPriority.NORMAL,
            tags=tags,
            aggregation_key=f"incident-{incident_id}",
        )

    @staticmethod
    def root_cause_identified(
        incident_id: str,
        title: str,
        root_cause: str,
        confidence: float | None = None,
        evidence: list[str] | None = None,
    ) -> DatadogEvent:
        """Build event for root cause identification.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            root_cause: Identified root cause
            confidence: AI confidence score
            evidence: Supporting evidence

        Returns:
            DatadogEvent for root cause identification
        """
        tags = [
            f"incident_id:{incident_id}",
            "event_type:root_cause_identified",
            "source:ai-incident-agent",
        ]

        text = f"**Root Cause Identified for**: {title}\n\n"
        text += f"**Root Cause**: {root_cause}\n"
        if confidence is not None:
            text += f"\n**AI Confidence**: {confidence * 100:.1f}%"
        if evidence:
            text += "\n\n**Evidence**:\n"
            for item in evidence[:5]:
                text += f"- {item}\n"

        return DatadogEvent(
            title=f"[ROOT CAUSE] {title}",
            text=text,
            alert_type=EventAlertType.RECOMMENDATION,
            priority=EventPriority.NORMAL,
            tags=tags,
            aggregation_key=f"incident-{incident_id}",
        )

    @staticmethod
    def remediation_executed(
        incident_id: str,
        title: str,
        action: str,
        result: str,
        success: bool = True,
    ) -> DatadogEvent:
        """Build event for remediation execution.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            action: Remediation action taken
            result: Result of the action
            success: Whether remediation succeeded

        Returns:
            DatadogEvent for remediation execution
        """
        tags = [
            f"incident_id:{incident_id}",
            "event_type:remediation_executed",
            f"remediation_success:{str(success).lower()}",
            "source:ai-incident-agent",
        ]

        text = f"**Remediation for**: {title}\n\n"
        text += f"**Action**: {action}\n\n"
        text += f"**Result**: {result}"

        return DatadogEvent(
            title=f"[REMEDIATION {'SUCCESS' if success else 'FAILED'}] {title}",
            text=text,
            alert_type=EventAlertType.SUCCESS if success else EventAlertType.ERROR,
            priority=EventPriority.NORMAL,
            tags=tags,
            aggregation_key=f"incident-{incident_id}",
        )


class IncidentMonitorBuilder:
    """Builder for incident-related Datadog monitors.

    Provides helper methods to construct monitors for common
    incident detection scenarios.
    """

    @staticmethod
    def cpu_threshold_monitor(
        name: str,
        service: str,
        namespace: str | None = None,
        critical_threshold: float = 90.0,
        warning_threshold: float = 80.0,
        message: str | None = None,
    ) -> DatadogMonitor:
        """Build CPU threshold monitor.

        Args:
            name: Monitor name
            service: Service name
            namespace: Kubernetes namespace
            critical_threshold: Critical CPU percentage
            warning_threshold: Warning CPU percentage
            message: Alert message

        Returns:
            DatadogMonitor for CPU threshold
        """
        tags_str = f"service:{service}"
        if namespace:
            tags_str += f",kube_namespace:{namespace}"

        query = f"avg(last_5m):avg:kubernetes.cpu.usage.total{{{tags_str}}} > {critical_threshold}"

        default_message = (
            f"High CPU usage detected on {service}.\n\n"
            f"@slack-incidents @pagerduty-platform\n\n"
            f"**Service**: {service}\n"
            f"**Namespace**: {namespace or 'N/A'}"
        )

        tags = [
            f"service:{service}",
            "alert_type:cpu",
            "source:ai-incident-agent",
        ]
        if namespace:
            tags.append(f"namespace:{namespace}")

        options = MonitorOptions(
            thresholds=MonitorThresholds(
                critical=critical_threshold,
                warning=warning_threshold,
            ),
            notify_no_data=True,
            no_data_timeframe=10,
            include_tags=True,
            require_full_window=True,
        )

        return DatadogMonitor(
            name=name,
            monitor_type=MonitorType.QUERY_ALERT,
            query=query,
            message=message or default_message,
            tags=tags,
            priority=2,
            options=options,
        )

    @staticmethod
    def error_rate_monitor(
        name: str,
        service: str,
        env: str | None = None,
        critical_threshold: float = 5.0,
        warning_threshold: float = 1.0,
        message: str | None = None,
    ) -> DatadogMonitor:
        """Build error rate monitor.

        Args:
            name: Monitor name
            service: Service name
            env: Environment
            critical_threshold: Critical error rate percentage
            warning_threshold: Warning error rate percentage
            message: Alert message

        Returns:
            DatadogMonitor for error rate
        """
        tags_str = f"service:{service}"
        if env:
            tags_str += f",env:{env}"

        # Error rate as percentage of total requests
        query = (
            f"avg(last_5m):"
            f"sum:trace.http.request.errors{{{tags_str}}}.as_rate() / "
            f"sum:trace.http.request.hits{{{tags_str}}}.as_rate() * 100 > {critical_threshold}"
        )

        default_message = (
            f"Elevated error rate detected on {service}.\n\n"
            f"@slack-incidents\n\n"
            f"**Service**: {service}\n"
            f"**Environment**: {env or 'N/A'}"
        )

        tags = [
            f"service:{service}",
            "alert_type:error_rate",
            "source:ai-incident-agent",
        ]
        if env:
            tags.append(f"env:{env}")

        options = MonitorOptions(
            thresholds=MonitorThresholds(
                critical=critical_threshold,
                warning=warning_threshold,
            ),
            notify_no_data=False,
            include_tags=True,
        )

        return DatadogMonitor(
            name=name,
            monitor_type=MonitorType.QUERY_ALERT,
            query=query,
            message=message or default_message,
            tags=tags,
            priority=2,
            options=options,
        )

    @staticmethod
    def latency_monitor(
        name: str,
        service: str,
        env: str | None = None,
        percentile: str = "p99",
        critical_threshold_ms: float = 1000.0,
        warning_threshold_ms: float = 500.0,
        message: str | None = None,
    ) -> DatadogMonitor:
        """Build latency monitor.

        Args:
            name: Monitor name
            service: Service name
            env: Environment
            percentile: Latency percentile (p50, p95, p99)
            critical_threshold_ms: Critical latency in milliseconds
            warning_threshold_ms: Warning latency in milliseconds
            message: Alert message

        Returns:
            DatadogMonitor for latency
        """
        tags_str = f"service:{service}"
        if env:
            tags_str += f",env:{env}"

        # Convert ms to seconds for Datadog query
        critical_sec = critical_threshold_ms / 1000
        warning_sec = warning_threshold_ms / 1000

        query = (
            f"avg(last_5m):{percentile}:trace.http.request.duration{{{tags_str}}} "
            f"> {critical_sec}"
        )

        default_message = (
            f"High latency detected on {service}.\n\n"
            f"@slack-incidents\n\n"
            f"**Service**: {service}\n"
            f"**Percentile**: {percentile}\n"
            f"**Environment**: {env or 'N/A'}"
        )

        tags = [
            f"service:{service}",
            "alert_type:latency",
            "source:ai-incident-agent",
        ]
        if env:
            tags.append(f"env:{env}")

        options = MonitorOptions(
            thresholds=MonitorThresholds(
                critical=critical_sec,
                warning=warning_sec,
            ),
            notify_no_data=False,
            include_tags=True,
        )

        return DatadogMonitor(
            name=name,
            monitor_type=MonitorType.QUERY_ALERT,
            query=query,
            message=message or default_message,
            tags=tags,
            priority=3,
            options=options,
        )

    @staticmethod
    def pod_restart_monitor(
        name: str,
        namespace: str,
        pod: str | None = None,
        critical_threshold: int = 5,
        warning_threshold: int = 3,
        message: str | None = None,
    ) -> DatadogMonitor:
        """Build pod restart monitor.

        Args:
            name: Monitor name
            namespace: Kubernetes namespace
            pod: Pod name (optional, monitors all pods if not specified)
            critical_threshold: Critical restart count
            warning_threshold: Warning restart count
            message: Alert message

        Returns:
            DatadogMonitor for pod restarts
        """
        tags_str = f"kube_namespace:{namespace}"
        if pod:
            tags_str += f",pod_name:{pod}*"

        query = (
            f"sum(last_15m):"
            f"sum:kubernetes.containers.restarts{{{tags_str}}}.as_count() "
            f"> {critical_threshold}"
        )

        default_message = (
            f"Pod restart threshold exceeded in {namespace}.\n\n"
            f"@slack-incidents\n\n"
            f"**Namespace**: {namespace}\n"
            f"**Pod Filter**: {pod or 'all'}"
        )

        tags = [
            f"namespace:{namespace}",
            "alert_type:pod_restart",
            "source:ai-incident-agent",
        ]
        if pod:
            tags.append(f"pod:{pod}")

        options = MonitorOptions(
            thresholds=MonitorThresholds(
                critical=float(critical_threshold),
                warning=float(warning_threshold),
            ),
            notify_no_data=False,
            include_tags=True,
        )

        return DatadogMonitor(
            name=name,
            monitor_type=MonitorType.QUERY_ALERT,
            query=query,
            message=message or default_message,
            tags=tags,
            priority=2,
            options=options,
        )


class DatadogEventManager:
    """Manager for Datadog events and monitors.

    This class provides methods to send events to Datadog, create monitors,
    and add annotations to dashboards for incident tracking.
    """

    def __init__(
        self,
        config: DatadogConfig | None = None,
    ) -> None:
        """Initialize the event manager.

        Args:
            config: Datadog configuration
        """
        self.config = config or DatadogConfig()
        self._client: DatadogClient | None = None
        self._logger = logger.bind(component="datadog_event_manager")

    async def __aenter__(self) -> "DatadogEventManager":
        """Enter async context manager."""
        self._client = DatadogClient(self.config)
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Exit async context manager."""
        if self._client:
            await self._client.__aexit__(*args)
            self._client = None

    def _get_client(self) -> DatadogClient:
        """Get or create the Datadog client."""
        if self._client is None:
            self._client = DatadogClient(self.config)
        return self._client

    async def close(self) -> None:
        """Close the underlying client."""
        if self._client:
            await self._client.close()
            self._client = None

    async def send_event(self, event: DatadogEvent) -> int | None:
        """Send an event to Datadog.

        Args:
            event: Event to send

        Returns:
            Event ID if successful, None otherwise
        """
        client = self._get_client()

        try:
            result = await client.create_event(**event.to_dict())
            event_id = result.get("event", {}).get("id")

            self._logger.info(
                "Event sent to Datadog",
                event_id=event_id,
                title=event.title,
            )

            return event_id

        except DatadogClientError as e:
            self._logger.error(
                "Failed to send event",
                title=event.title,
                error=str(e),
            )
            return None

    async def send_incident_created_event(
        self,
        incident_id: str,
        title: str,
        severity: str,
        affected_services: list[str] | None = None,
        namespace: str | None = None,
        description: str | None = None,
    ) -> int | None:
        """Send an incident created event.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            severity: Incident severity
            affected_services: List of affected services
            namespace: Kubernetes namespace
            description: Incident description

        Returns:
            Event ID if successful, None otherwise
        """
        event = IncidentEventBuilder.incident_created(
            incident_id=incident_id,
            title=title,
            severity=severity,
            affected_services=affected_services,
            namespace=namespace,
            description=description,
        )
        return await self.send_event(event)

    async def send_incident_updated_event(
        self,
        incident_id: str,
        title: str,
        update_message: str,
        status: str | None = None,
    ) -> int | None:
        """Send an incident updated event.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            update_message: Update message
            status: New incident status

        Returns:
            Event ID if successful, None otherwise
        """
        event = IncidentEventBuilder.incident_updated(
            incident_id=incident_id,
            title=title,
            update_message=update_message,
            status=status,
        )
        return await self.send_event(event)

    async def send_incident_resolved_event(
        self,
        incident_id: str,
        title: str,
        resolution_message: str,
        root_cause: str | None = None,
        duration_seconds: float | None = None,
    ) -> int | None:
        """Send an incident resolved event.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            resolution_message: Resolution details
            root_cause: Identified root cause
            duration_seconds: Incident duration

        Returns:
            Event ID if successful, None otherwise
        """
        event = IncidentEventBuilder.incident_resolved(
            incident_id=incident_id,
            title=title,
            resolution_message=resolution_message,
            root_cause=root_cause,
            duration_seconds=duration_seconds,
        )
        return await self.send_event(event)

    async def send_root_cause_event(
        self,
        incident_id: str,
        title: str,
        root_cause: str,
        confidence: float | None = None,
        evidence: list[str] | None = None,
    ) -> int | None:
        """Send a root cause identified event.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            root_cause: Identified root cause
            confidence: AI confidence score
            evidence: Supporting evidence

        Returns:
            Event ID if successful, None otherwise
        """
        event = IncidentEventBuilder.root_cause_identified(
            incident_id=incident_id,
            title=title,
            root_cause=root_cause,
            confidence=confidence,
            evidence=evidence,
        )
        return await self.send_event(event)

    async def send_remediation_event(
        self,
        incident_id: str,
        title: str,
        action: str,
        result: str,
        success: bool = True,
    ) -> int | None:
        """Send a remediation executed event.

        Args:
            incident_id: Unique incident ID
            title: Incident title
            action: Remediation action taken
            result: Result of the action
            success: Whether remediation succeeded

        Returns:
            Event ID if successful, None otherwise
        """
        event = IncidentEventBuilder.remediation_executed(
            incident_id=incident_id,
            title=title,
            action=action,
            result=result,
            success=success,
        )
        return await self.send_event(event)

    async def create_monitor(self, monitor: DatadogMonitor) -> int | None:
        """Create a monitor in Datadog.

        Args:
            monitor: Monitor to create

        Returns:
            Monitor ID if successful, None otherwise
        """
        client = self._get_client()

        try:
            result = await client.create_monitor(**monitor.to_dict())
            monitor_id = result.get("id")

            self._logger.info(
                "Monitor created in Datadog",
                monitor_id=monitor_id,
                name=monitor.name,
            )

            return monitor_id

        except DatadogClientError as e:
            self._logger.error(
                "Failed to create monitor",
                name=monitor.name,
                error=str(e),
            )
            return None

    async def create_cpu_monitor(
        self,
        name: str,
        service: str,
        namespace: str | None = None,
        critical_threshold: float = 90.0,
        warning_threshold: float = 80.0,
        message: str | None = None,
    ) -> int | None:
        """Create a CPU threshold monitor.

        Args:
            name: Monitor name
            service: Service name
            namespace: Kubernetes namespace
            critical_threshold: Critical CPU percentage
            warning_threshold: Warning CPU percentage
            message: Alert message

        Returns:
            Monitor ID if successful, None otherwise
        """
        monitor = IncidentMonitorBuilder.cpu_threshold_monitor(
            name=name,
            service=service,
            namespace=namespace,
            critical_threshold=critical_threshold,
            warning_threshold=warning_threshold,
            message=message,
        )
        return await self.create_monitor(monitor)

    async def create_error_rate_monitor(
        self,
        name: str,
        service: str,
        env: str | None = None,
        critical_threshold: float = 5.0,
        warning_threshold: float = 1.0,
        message: str | None = None,
    ) -> int | None:
        """Create an error rate monitor.

        Args:
            name: Monitor name
            service: Service name
            env: Environment
            critical_threshold: Critical error rate percentage
            warning_threshold: Warning error rate percentage
            message: Alert message

        Returns:
            Monitor ID if successful, None otherwise
        """
        monitor = IncidentMonitorBuilder.error_rate_monitor(
            name=name,
            service=service,
            env=env,
            critical_threshold=critical_threshold,
            warning_threshold=warning_threshold,
            message=message,
        )
        return await self.create_monitor(monitor)

    async def create_latency_monitor(
        self,
        name: str,
        service: str,
        env: str | None = None,
        percentile: str = "p99",
        critical_threshold_ms: float = 1000.0,
        warning_threshold_ms: float = 500.0,
        message: str | None = None,
    ) -> int | None:
        """Create a latency monitor.

        Args:
            name: Monitor name
            service: Service name
            env: Environment
            percentile: Latency percentile (p50, p95, p99)
            critical_threshold_ms: Critical latency in milliseconds
            warning_threshold_ms: Warning latency in milliseconds
            message: Alert message

        Returns:
            Monitor ID if successful, None otherwise
        """
        monitor = IncidentMonitorBuilder.latency_monitor(
            name=name,
            service=service,
            env=env,
            percentile=percentile,
            critical_threshold_ms=critical_threshold_ms,
            warning_threshold_ms=warning_threshold_ms,
            message=message,
        )
        return await self.create_monitor(monitor)

    async def create_pod_restart_monitor(
        self,
        name: str,
        namespace: str,
        pod: str | None = None,
        critical_threshold: int = 5,
        warning_threshold: int = 3,
        message: str | None = None,
    ) -> int | None:
        """Create a pod restart monitor.

        Args:
            name: Monitor name
            namespace: Kubernetes namespace
            pod: Pod name (optional)
            critical_threshold: Critical restart count
            warning_threshold: Warning restart count
            message: Alert message

        Returns:
            Monitor ID if successful, None otherwise
        """
        monitor = IncidentMonitorBuilder.pod_restart_monitor(
            name=name,
            namespace=namespace,
            pod=pod,
            critical_threshold=critical_threshold,
            warning_threshold=warning_threshold,
            message=message,
        )
        return await self.create_monitor(monitor)

    async def get_monitor(self, monitor_id: int) -> dict[str, Any] | None:
        """Get monitor details.

        Args:
            monitor_id: Monitor ID

        Returns:
            Monitor details or None if not found
        """
        client = self._get_client()

        try:
            return await client.get_monitor(monitor_id)
        except DatadogClientError as e:
            self._logger.error(
                "Failed to get monitor",
                monitor_id=monitor_id,
                error=str(e),
            )
            return None

    async def mute_monitor(
        self,
        monitor_id: int,
        scope: str | None = None,
        end_timestamp: int | None = None,
    ) -> bool:
        """Mute a monitor.

        Args:
            monitor_id: Monitor ID
            scope: Scope to mute
            end_timestamp: Unix timestamp when mute ends

        Returns:
            True if successful, False otherwise
        """
        client = self._get_client()

        try:
            await client.mute_monitor(
                monitor_id=monitor_id,
                scope=scope,
                end=end_timestamp,
            )
            self._logger.info("Monitor muted", monitor_id=monitor_id)
            return True
        except DatadogClientError as e:
            self._logger.error(
                "Failed to mute monitor",
                monitor_id=monitor_id,
                error=str(e),
            )
            return False

    async def delete_monitor(self, monitor_id: int) -> bool:
        """Delete a monitor.

        Args:
            monitor_id: Monitor ID

        Returns:
            True if successful, False otherwise
        """
        client = self._get_client()

        try:
            await client.delete_monitor(monitor_id)
            self._logger.info("Monitor deleted", monitor_id=monitor_id)
            return True
        except DatadogClientError as e:
            self._logger.error(
                "Failed to delete monitor",
                monitor_id=monitor_id,
                error=str(e),
            )
            return False

    async def health_check(self) -> bool:
        """Check if Datadog event API is accessible.

        Returns:
            True if healthy, False otherwise
        """
        try:
            client = self._get_client()
            return await client.health_check()
        except Exception as e:
            self._logger.error("Health check failed", error=str(e))
            return False
