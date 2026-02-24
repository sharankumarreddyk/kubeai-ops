"""Datadog logs querying for incident correlation.

This module provides functionality to query Datadog logs as an alternative
or supplement to Loki for the KubeAI-Ops AI incident agent.

Example usage:
    from agent.integrations.datadog import DatadogLogCorrelator, DatadogConfig

    config = DatadogConfig()
    correlator = DatadogLogCorrelator(config)

    async with correlator:
        findings = await correlator.correlate_incident_logs(incident)
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

import structlog

from .client import DatadogClient, DatadogConfig, DatadogClientError

logger = structlog.get_logger(__name__)


class LogStatus(str, Enum):
    """Log entry status/severity levels."""

    DEBUG = "debug"
    INFO = "info"
    WARN = "warn"
    ERROR = "error"
    CRITICAL = "critical"
    EMERGENCY = "emergency"


class LogSortOrder(str, Enum):
    """Sort order for log queries."""

    ASC = "asc"
    DESC = "desc"


@dataclass
class DatadogLogEntry:
    """A single log entry from Datadog.

    Attributes:
        id: Unique log entry ID
        timestamp: Log entry timestamp
        message: Log message content
        status: Log status/severity
        service: Service that generated the log
        host: Host that generated the log
        source: Log source
        tags: Associated tags
        attributes: Additional attributes
    """

    id: str
    timestamp: datetime
    message: str
    status: str
    service: str | None = None
    host: str | None = None
    source: str | None = None
    tags: list[str] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "timestamp": self.timestamp.isoformat(),
            "message": self.message,
            "status": self.status,
            "service": self.service,
            "host": self.host,
            "source": self.source,
            "tags": self.tags,
            "attributes": self.attributes,
        }


@dataclass
class LogSearchResult:
    """Result of a log search query.

    Attributes:
        logs: List of log entries
        total_count: Total number of matching logs
        status: Query status
        next_cursor: Cursor for pagination
        query: Original query string
        time_range: Time range of the query
    """

    logs: list[DatadogLogEntry]
    total_count: int
    status: str
    next_cursor: str | None = None
    query: str = ""
    time_range: dict[str, str] = field(default_factory=dict)

    @property
    def has_more(self) -> bool:
        """Check if there are more results to fetch."""
        return self.next_cursor is not None


class LogQueryRequest(BaseModel):
    """Request model for log queries.

    Attributes:
        query: Log search query
        start: Start time for search
        end: End time for search
        limit: Maximum number of logs to return
        sort: Sort order
        indexes: Log indexes to search
    """

    query: str = Field(..., description="Datadog log search query")
    start: datetime | None = Field(
        default=None,
        description="Start time (defaults to 15 minutes ago)",
    )
    end: datetime | None = Field(
        default=None,
        description="End time (defaults to now)",
    )
    limit: int = Field(
        default=100,
        description="Maximum number of logs to return",
        ge=1,
        le=1000,
    )
    sort: LogSortOrder = Field(
        default=LogSortOrder.DESC,
        description="Sort order",
    )
    indexes: list[str] | None = Field(
        default=None,
        description="Log indexes to search",
    )


class DatadogLogQueryBuilder:
    """Builder for Datadog log queries.

    Provides helper methods to construct common Datadog log queries
    for incident correlation.
    """

    @staticmethod
    def service_errors(
        service: str,
        namespace: str | None = None,
        env: str | None = None,
    ) -> str:
        """Build query for service error logs.

        Args:
            service: Service name
            namespace: Kubernetes namespace
            env: Environment

        Returns:
            Datadog log query string
        """
        parts = [f"service:{service}", "status:(error OR critical OR emergency)"]

        if namespace:
            parts.append(f"kube_namespace:{namespace}")
        if env:
            parts.append(f"env:{env}")

        return " ".join(parts)

    @staticmethod
    def pod_logs(
        pod: str,
        namespace: str | None = None,
        container: str | None = None,
        status: LogStatus | None = None,
    ) -> str:
        """Build query for pod logs.

        Args:
            pod: Pod name (supports wildcards)
            namespace: Kubernetes namespace
            container: Container name
            status: Log status filter

        Returns:
            Datadog log query string
        """
        parts = [f"pod_name:{pod}*"]

        if namespace:
            parts.append(f"kube_namespace:{namespace}")
        if container:
            parts.append(f"container_name:{container}")
        if status:
            parts.append(f"status:{status.value}")

        return " ".join(parts)

    @staticmethod
    def trace_id_search(trace_id: str) -> str:
        """Build query to search for logs with a specific trace ID.

        Args:
            trace_id: Trace ID to search for

        Returns:
            Datadog log query string
        """
        return f"trace_id:{trace_id} OR @trace_id:{trace_id}"

    @staticmethod
    def error_pattern_search(
        pattern: str,
        service: str | None = None,
        namespace: str | None = None,
    ) -> str:
        """Build query to search for error patterns.

        Args:
            pattern: Error pattern to search for
            service: Service name filter
            namespace: Kubernetes namespace filter

        Returns:
            Datadog log query string
        """
        parts = [f'"{pattern}"', "status:(error OR critical OR warn)"]

        if service:
            parts.append(f"service:{service}")
        if namespace:
            parts.append(f"kube_namespace:{namespace}")

        return " ".join(parts)

    @staticmethod
    def exception_search(
        service: str | None = None,
        namespace: str | None = None,
    ) -> str:
        """Build query to search for exceptions/stack traces.

        Args:
            service: Service name filter
            namespace: Kubernetes namespace filter

        Returns:
            Datadog log query string
        """
        parts = [
            "(exception OR traceback OR stacktrace OR panic OR fatal)",
            "status:(error OR critical)",
        ]

        if service:
            parts.append(f"service:{service}")
        if namespace:
            parts.append(f"kube_namespace:{namespace}")

        return " ".join(parts)

    @staticmethod
    def host_logs(
        host: str,
        status: LogStatus | None = None,
    ) -> str:
        """Build query for host logs.

        Args:
            host: Host name
            status: Log status filter

        Returns:
            Datadog log query string
        """
        parts = [f"host:{host}"]

        if status:
            parts.append(f"status:{status.value}")

        return " ".join(parts)

    @staticmethod
    def http_errors(
        service: str | None = None,
        status_code_prefix: str = "5",
    ) -> str:
        """Build query for HTTP error logs.

        Args:
            service: Service name filter
            status_code_prefix: HTTP status code prefix (e.g., "5" for 5xx)

        Returns:
            Datadog log query string
        """
        parts = [f"@http.status_code:{status_code_prefix}*"]

        if service:
            parts.append(f"service:{service}")

        return " ".join(parts)


@dataclass
class LogCorrelationFindings:
    """Findings from log correlation analysis.

    Attributes:
        error_patterns: List of error patterns found
        stack_traces: List of stack traces found
        trace_ids: Set of trace IDs found
        related_services: Set of services involved
        log_summary: Summary of findings
        raw_logs: Sample of raw logs
        error_count: Total number of error logs
        warning_count: Total number of warning logs
    """

    error_patterns: list[dict[str, Any]] = field(default_factory=list)
    stack_traces: list[str] = field(default_factory=list)
    trace_ids: set[str] = field(default_factory=set)
    related_services: set[str] = field(default_factory=set)
    log_summary: list[str] = field(default_factory=list)
    raw_logs: list[DatadogLogEntry] = field(default_factory=list)
    error_count: int = 0
    warning_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "error_patterns": self.error_patterns,
            "stack_traces": self.stack_traces[:10],  # Limit stack traces
            "trace_ids": list(self.trace_ids),
            "related_services": list(self.related_services),
            "log_summary": self.log_summary,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
        }


class DatadogLogCorrelator:
    """Correlates Datadog logs with incidents for AI analysis.

    This class provides methods to query Datadog logs and extract
    relevant information for incident analysis.
    """

    # Common error patterns to extract
    ERROR_PATTERNS = [
        r"(?i)error[:\s]+(.+?)(?:\n|$)",
        r"(?i)exception[:\s]+(.+?)(?:\n|$)",
        r"(?i)failed[:\s]+(.+?)(?:\n|$)",
        r"(?i)panic[:\s]+(.+?)(?:\n|$)",
        r"(?i)fatal[:\s]+(.+?)(?:\n|$)",
        r"(?i)timeout[:\s]+(.+?)(?:\n|$)",
        r"(?i)connection refused",
        r"(?i)out of memory",
        r"(?i)disk full",
    ]

    # Trace ID patterns for correlation
    TRACE_ID_PATTERNS = [
        r"trace[_-]?id[\":\s=]+([a-f0-9]{32})",
        r"traceid[\":\s=]+([a-f0-9]{32})",
        r"dd\.trace_id[\":\s=]+([a-f0-9]+)",
        r"x-request-id[\":\s=]+([a-f0-9-]{36})",
        r"correlation[_-]?id[\":\s=]+([a-f0-9-]{36})",
    ]

    # Stack trace patterns
    STACK_TRACE_PATTERNS = [
        r"(Traceback \(most recent call last\):[\s\S]+?(?=\n\n|\Z))",  # Python
        r"(at .+\(.+:\d+\)(?:\n\s+at .+\(.+:\d+\))+)",  # Java/JS
        r"(goroutine \d+ \[.+\]:[\s\S]+?(?=\n\n|\Z))",  # Go
        r"(panic:.*(?:\n.*)+)",  # Go panic
        r"(Error:.*\n\s+at.*(?:\n\s+at.*)*)",  # Node.js
    ]

    def __init__(
        self,
        config: DatadogConfig | None = None,
        max_log_entries: int = 1000,
        correlation_window_minutes: int = 15,
    ) -> None:
        """Initialize the log correlator.

        Args:
            config: Datadog configuration
            max_log_entries: Maximum log entries to fetch per query
            correlation_window_minutes: Time window around alerts for log correlation
        """
        self.config = config or DatadogConfig()
        self._client: DatadogClient | None = None
        self.max_log_entries = max_log_entries
        self.correlation_window_minutes = correlation_window_minutes
        self._logger = logger.bind(component="datadog_log_correlator")

    async def __aenter__(self) -> "DatadogLogCorrelator":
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

    def _parse_log_entries(self, raw_data: dict[str, Any]) -> list[DatadogLogEntry]:
        """Parse raw Datadog API response into log entries.

        Args:
            raw_data: Raw API response

        Returns:
            List of parsed log entries
        """
        entries = []

        for log in raw_data.get("data", []):
            attributes = log.get("attributes", {})

            # Parse timestamp
            timestamp_str = attributes.get("timestamp")
            try:
                if timestamp_str:
                    # Handle various timestamp formats
                    if timestamp_str.endswith("Z"):
                        timestamp = datetime.fromisoformat(
                            timestamp_str.replace("Z", "+00:00")
                        )
                    else:
                        timestamp = datetime.fromisoformat(timestamp_str)
                else:
                    timestamp = datetime.now(timezone.utc)
            except ValueError:
                timestamp = datetime.now(timezone.utc)

            entry = DatadogLogEntry(
                id=log.get("id", ""),
                timestamp=timestamp,
                message=attributes.get("message", ""),
                status=attributes.get("status", "info"),
                service=attributes.get("service"),
                host=attributes.get("host"),
                source=attributes.get("source"),
                tags=attributes.get("tags", []),
                attributes=attributes.get("attributes", {}),
            )
            entries.append(entry)

        return entries

    async def search_logs(
        self,
        query: str,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        sort_order: LogSortOrder = LogSortOrder.DESC,
        indexes: list[str] | None = None,
    ) -> LogSearchResult:
        """Search logs in Datadog.

        Args:
            query: Datadog log query string
            start: Start time (defaults to 15 minutes ago)
            end: End time (defaults to now)
            limit: Maximum number of logs to return
            sort_order: Sort order
            indexes: Log indexes to search

        Returns:
            Log search result
        """
        client = self._get_client()

        if end is None:
            end = datetime.now(timezone.utc)
        if start is None:
            start = end - timedelta(minutes=15)

        try:
            raw_data = await client.search_logs(
                query=query,
                start=start,
                end=end,
                limit=min(limit, self.max_log_entries),
                sort_order=sort_order.value,
                indexes=indexes,
            )

            logs = self._parse_log_entries(raw_data)

            # Extract pagination cursor if present
            next_cursor = None
            if "meta" in raw_data and "page" in raw_data["meta"]:
                next_cursor = raw_data["meta"]["page"].get("after")

            return LogSearchResult(
                logs=logs,
                total_count=len(logs),
                status="ok",
                next_cursor=next_cursor,
                query=query,
                time_range={
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                },
            )

        except DatadogClientError as e:
            self._logger.error(
                "Failed to search logs",
                query=query,
                error=str(e),
            )
            return LogSearchResult(
                logs=[],
                total_count=0,
                status="error",
                query=query,
            )

    async def correlate_service_logs(
        self,
        service: str,
        reference_time: datetime | None = None,
        namespace: str | None = None,
        env: str | None = None,
    ) -> LogCorrelationFindings:
        """Correlate logs for a specific service.

        Args:
            service: Service name
            reference_time: Reference time for correlation window
            namespace: Kubernetes namespace
            env: Environment

        Returns:
            Log correlation findings
        """
        if reference_time is None:
            reference_time = datetime.now(timezone.utc)

        start = reference_time - timedelta(minutes=self.correlation_window_minutes)
        end = reference_time + timedelta(minutes=5)

        self._logger.info(
            "Correlating logs for service",
            service=service,
            start=start.isoformat(),
            end=end.isoformat(),
        )

        findings = LogCorrelationFindings()

        # Query error logs
        error_query = DatadogLogQueryBuilder.service_errors(service, namespace, env)
        error_result = await self.search_logs(
            query=error_query,
            start=start,
            end=end,
            limit=500,
        )

        findings.error_count = error_result.total_count
        findings.raw_logs.extend(error_result.logs[:50])

        # Extract patterns from error logs
        for log in error_result.logs:
            self._extract_findings(log, findings)
            findings.related_services.add(service)

        # Query exception/stack trace logs
        exception_query = DatadogLogQueryBuilder.exception_search(service, namespace)
        exception_result = await self.search_logs(
            query=exception_query,
            start=start,
            end=end,
            limit=100,
        )

        for log in exception_result.logs:
            self._extract_stack_traces(log.message, findings)

        # Generate summary
        self._generate_summary(findings)

        return findings

    async def correlate_pod_logs(
        self,
        pod: str,
        namespace: str | None = None,
        reference_time: datetime | None = None,
    ) -> LogCorrelationFindings:
        """Correlate logs for a specific pod.

        Args:
            pod: Pod name
            namespace: Kubernetes namespace
            reference_time: Reference time for correlation window

        Returns:
            Log correlation findings
        """
        if reference_time is None:
            reference_time = datetime.now(timezone.utc)

        start = reference_time - timedelta(minutes=self.correlation_window_minutes)
        end = reference_time + timedelta(minutes=5)

        self._logger.info(
            "Correlating logs for pod",
            pod=pod,
            namespace=namespace,
            start=start.isoformat(),
            end=end.isoformat(),
        )

        findings = LogCorrelationFindings()

        # Query pod error logs
        error_query = DatadogLogQueryBuilder.pod_logs(
            pod=pod,
            namespace=namespace,
            status=LogStatus.ERROR,
        )
        error_result = await self.search_logs(
            query=error_query,
            start=start,
            end=end,
            limit=500,
        )

        findings.error_count = error_result.total_count
        findings.raw_logs.extend(error_result.logs[:50])

        # Also get warnings
        warn_query = DatadogLogQueryBuilder.pod_logs(
            pod=pod,
            namespace=namespace,
            status=LogStatus.WARN,
        )
        warn_result = await self.search_logs(
            query=warn_query,
            start=start,
            end=end,
            limit=200,
        )

        findings.warning_count = warn_result.total_count

        # Extract patterns from all logs
        for log in error_result.logs + warn_result.logs:
            self._extract_findings(log, findings)
            if log.service:
                findings.related_services.add(log.service)

        # Generate summary
        self._generate_summary(findings)

        return findings

    async def search_by_trace_id(
        self,
        trace_id: str,
        time_range_hours: int = 24,
    ) -> list[DatadogLogEntry]:
        """Search for logs associated with a specific trace ID.

        Args:
            trace_id: Trace ID to search for
            time_range_hours: Time range to search (hours back from now)

        Returns:
            List of log entries with the trace ID
        """
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=time_range_hours)

        query = DatadogLogQueryBuilder.trace_id_search(trace_id)
        result = await self.search_logs(
            query=query,
            start=start,
            end=end,
            limit=500,
            sort_order=LogSortOrder.ASC,
        )

        self._logger.info(
            "Found logs for trace ID",
            trace_id=trace_id,
            count=result.total_count,
        )

        return result.logs

    async def get_service_error_rate(
        self,
        service: str,
        window_minutes: int = 15,
    ) -> dict[str, Any]:
        """Calculate error rate for a service from logs.

        Args:
            service: Service name
            window_minutes: Time window in minutes

        Returns:
            Error rate statistics
        """
        end = datetime.now(timezone.utc)
        start = end - timedelta(minutes=window_minutes)

        # Query all logs for service
        all_query = f"service:{service}"
        all_result = await self.search_logs(
            query=all_query,
            start=start,
            end=end,
            limit=1000,
        )

        # Query error logs for service
        error_query = DatadogLogQueryBuilder.service_errors(service)
        error_result = await self.search_logs(
            query=error_query,
            start=start,
            end=end,
            limit=1000,
        )

        total = all_result.total_count
        errors = error_result.total_count
        rate = (errors / total * 100) if total > 0 else 0

        return {
            "service": service,
            "window_minutes": window_minutes,
            "total_logs": total,
            "error_logs": errors,
            "error_rate_percent": round(rate, 2),
            "time_range": {
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
        }

    def _extract_findings(
        self,
        log: DatadogLogEntry,
        findings: LogCorrelationFindings,
    ) -> None:
        """Extract findings from a log entry.

        Args:
            log: Log entry to analyze
            findings: Findings object to update
        """
        message = log.message

        # Extract error patterns
        for pattern in self.ERROR_PATTERNS:
            matches = re.findall(pattern, message, re.IGNORECASE)
            for match in matches:
                if isinstance(match, str) and len(match) > 5:
                    error_entry = {
                        "pattern": match.strip()[:200],
                        "timestamp": log.timestamp.isoformat(),
                        "service": log.service,
                        "status": log.status,
                    }
                    if error_entry not in findings.error_patterns:
                        findings.error_patterns.append(error_entry)

        # Extract trace IDs
        for pattern in self.TRACE_ID_PATTERNS:
            matches = re.findall(pattern, message, re.IGNORECASE)
            findings.trace_ids.update(matches)

        # Check attributes for trace ID
        if "trace_id" in log.attributes:
            findings.trace_ids.add(str(log.attributes["trace_id"]))
        if "dd.trace_id" in log.attributes:
            findings.trace_ids.add(str(log.attributes["dd.trace_id"]))

        # Extract stack traces
        self._extract_stack_traces(message, findings)

    def _extract_stack_traces(
        self,
        message: str,
        findings: LogCorrelationFindings,
    ) -> None:
        """Extract stack traces from log message.

        Args:
            message: Log message to analyze
            findings: Findings object to update
        """
        for pattern in self.STACK_TRACE_PATTERNS:
            matches = re.findall(pattern, message, re.MULTILINE)
            for match in matches:
                trace = match.strip()[:2000]  # Limit length
                if trace and trace not in findings.stack_traces:
                    findings.stack_traces.append(trace)

    def _generate_summary(self, findings: LogCorrelationFindings) -> None:
        """Generate a summary of log findings.

        Args:
            findings: Findings object to update with summary
        """
        summary = []

        if findings.error_count > 0:
            summary.append(f"Found {findings.error_count} error logs")

        if findings.warning_count > 0:
            summary.append(f"Found {findings.warning_count} warning logs")

        if findings.error_patterns:
            unique_patterns = len(set(p["pattern"][:30] for p in findings.error_patterns))
            summary.append(f"Identified {unique_patterns} unique error patterns")

            # List top error patterns
            pattern_counts: dict[str, int] = {}
            for p in findings.error_patterns:
                key = p["pattern"][:50]
                pattern_counts[key] = pattern_counts.get(key, 0) + 1

            top_patterns = sorted(
                pattern_counts.items(),
                key=lambda x: x[1],
                reverse=True,
            )[:3]

            for pattern, count in top_patterns:
                summary.append(f"  - '{pattern}...' ({count} occurrences)")

        if findings.stack_traces:
            summary.append(f"Found {len(findings.stack_traces)} stack traces")

        if findings.trace_ids:
            summary.append(
                f"Found {len(findings.trace_ids)} unique trace IDs for correlation"
            )

        if len(findings.related_services) > 1:
            services_str = ", ".join(list(findings.related_services)[:5])
            summary.append(
                f"Logs from {len(findings.related_services)} services: {services_str}"
            )

        findings.log_summary = summary

    async def health_check(self) -> bool:
        """Check if Datadog log search is accessible.

        Returns:
            True if healthy, False otherwise
        """
        try:
            # Try a simple log search
            result = await self.search_logs(
                query="*",
                limit=1,
            )
            return result.status == "ok"
        except Exception as e:
            self._logger.error("Health check failed", error=str(e))
            return False
