"""Datadog integration for KubeAI-Ops AI incident agent.

This module provides comprehensive integration with Datadog for:
- Querying metrics as an alternative/supplement to Prometheus
- Querying logs as an alternative/supplement to Loki
- Sending incident events for unified timeline tracking
- Accessing APM traces for distributed tracing context
- Creating and managing monitors programmatically
- Adding incident annotations to dashboards

Example usage:
    from agent.integrations.datadog import (
        DatadogClient,
        DatadogConfig,
        DatadogMetricsAnalyzer,
        DatadogLogCorrelator,
        DatadogEventManager,
    )

    # Configure from environment variables (DD_API_KEY, DD_APP_KEY, DD_SITE)
    config = DatadogConfig()

    # Query metrics for incident analysis
    async with DatadogMetricsAnalyzer(config) as analyzer:
        metrics = await analyzer.get_incident_metrics(
            namespace="production",
            service="api-gateway",
        )

    # Correlate logs for incident
    async with DatadogLogCorrelator(config) as correlator:
        findings = await correlator.correlate_service_logs(
            service="api-gateway",
        )

    # Send incident event to Datadog
    async with DatadogEventManager(config) as manager:
        event_id = await manager.send_incident_created_event(
            incident_id="inc-12345",
            title="High CPU Usage",
            severity="critical",
            affected_services=["api-gateway"],
        )

        # Create monitor programmatically
        monitor_id = await manager.create_cpu_monitor(
            name="API Gateway CPU Alert",
            service="api-gateway",
            critical_threshold=90.0,
        )

Environment Variables:
    DD_API_KEY: Datadog API key (required)
    DD_APP_KEY: Datadog Application key (required for some API calls)
    DD_SITE: Datadog site (default: datadoghq.com)
             Supported values: datadoghq.com, datadoghq.eu, us3.datadoghq.com,
                              us5.datadoghq.com, ap1.datadoghq.com, ddog-gov.com

API Endpoints Supported:
    - /api/v1/query - Metrics queries
    - /api/v2/logs/events/search - Log search
    - /api/v1/events - Create and retrieve events
    - /api/v1/monitor - Monitor management (create, read, update, delete)
    - /api/v1/validate - Credential validation
    - /api/v1/hosts - Host information
"""

# Client
from .client import (
    DatadogClient,
    DatadogConfig,
    DatadogSite,
    DatadogClientError,
    DatadogAuthenticationError,
    DatadogRateLimitError,
    DatadogNotFoundError,
    DatadogValidationError,
    RateLimiter,
)

# Metrics
from .metrics import (
    DatadogMetricsAnalyzer,
    DatadogMetricType,
    DatadogMetricPoint,
    DatadogMetricSeries,
    DatadogMetricAnomaly,
    DatadogQueryBuilder,
    MetricAggregation,
    MetricQueryRequest,
    MetricQueryResponse,
)

# Logs
from .logs import (
    DatadogLogCorrelator,
    DatadogLogEntry,
    DatadogLogQueryBuilder,
    LogCorrelationFindings,
    LogSearchResult,
    LogStatus,
    LogSortOrder,
    LogQueryRequest,
)

# Events and Monitors
from .events import (
    DatadogEventManager,
    DatadogEvent,
    DatadogMonitor,
    EventAlertType,
    EventPriority,
    MonitorType,
    MonitorThresholds,
    MonitorOptions,
    IncidentEventBuilder,
    IncidentMonitorBuilder,
)

__all__ = [
    # Client
    "DatadogClient",
    "DatadogConfig",
    "DatadogSite",
    "DatadogClientError",
    "DatadogAuthenticationError",
    "DatadogRateLimitError",
    "DatadogNotFoundError",
    "DatadogValidationError",
    "RateLimiter",
    # Metrics
    "DatadogMetricsAnalyzer",
    "DatadogMetricType",
    "DatadogMetricPoint",
    "DatadogMetricSeries",
    "DatadogMetricAnomaly",
    "DatadogQueryBuilder",
    "MetricAggregation",
    "MetricQueryRequest",
    "MetricQueryResponse",
    # Logs
    "DatadogLogCorrelator",
    "DatadogLogEntry",
    "DatadogLogQueryBuilder",
    "LogCorrelationFindings",
    "LogSearchResult",
    "LogStatus",
    "LogSortOrder",
    "LogQueryRequest",
    # Events and Monitors
    "DatadogEventManager",
    "DatadogEvent",
    "DatadogMonitor",
    "EventAlertType",
    "EventPriority",
    "MonitorType",
    "MonitorThresholds",
    "MonitorOptions",
    "IncidentEventBuilder",
    "IncidentMonitorBuilder",
]


# Convenience function for quick setup
def create_datadog_integration(
    api_key: str | None = None,
    app_key: str | None = None,
    site: str | None = None,
) -> tuple[DatadogMetricsAnalyzer, DatadogLogCorrelator, DatadogEventManager]:
    """Create all Datadog integration components with shared configuration.

    Args:
        api_key: Datadog API key (uses DD_API_KEY env var if not provided)
        app_key: Datadog Application key (uses DD_APP_KEY env var if not provided)
        site: Datadog site (uses DD_SITE env var if not provided)

    Returns:
        Tuple of (metrics_analyzer, log_correlator, event_manager)

    Example:
        metrics, logs, events = create_datadog_integration()

        async with metrics, logs, events:
            incident_metrics = await metrics.get_incident_metrics(...)
            log_findings = await logs.correlate_service_logs(...)
            await events.send_incident_created_event(...)
    """
    config_kwargs = {}
    if api_key:
        config_kwargs["api_key"] = api_key
    if app_key:
        config_kwargs["app_key"] = app_key
    if site:
        config_kwargs["site"] = site

    config = DatadogConfig(**config_kwargs)

    return (
        DatadogMetricsAnalyzer(config),
        DatadogLogCorrelator(config),
        DatadogEventManager(config),
    )
