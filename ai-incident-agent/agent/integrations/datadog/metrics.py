"""Datadog metrics querying for AI incident analysis.

This module provides functionality to query Datadog metrics as an alternative
or supplement to Prometheus for the KubeAI-Ops AI incident agent.

Example usage:
    from agent.integrations.datadog import DatadogMetricsAnalyzer, DatadogConfig

    config = DatadogConfig()
    analyzer = DatadogMetricsAnalyzer(config)

    async with analyzer:
        metrics = await analyzer.get_incident_metrics(
            namespace="production",
            service="api-gateway",
        )
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

import structlog

from .client import DatadogClient, DatadogConfig, DatadogClientError

logger = structlog.get_logger(__name__)


class DatadogMetricType(str, Enum):
    """Types of metrics to query from Datadog."""

    CPU = "cpu"
    MEMORY = "memory"
    NETWORK = "network"
    DISK = "disk"
    REQUESTS = "requests"
    ERRORS = "errors"
    LATENCY = "latency"
    APM = "apm"
    CUSTOM = "custom"


class MetricAggregation(str, Enum):
    """Aggregation functions for Datadog metrics."""

    AVG = "avg"
    SUM = "sum"
    MIN = "min"
    MAX = "max"
    COUNT = "count"


@dataclass
class DatadogMetricPoint:
    """A single metric data point.

    Attributes:
        timestamp: Unix timestamp of the point
        value: Metric value
    """

    timestamp: float
    value: float

    def to_datetime(self) -> datetime:
        """Convert timestamp to datetime."""
        return datetime.fromtimestamp(self.timestamp, tz=timezone.utc)


@dataclass
class DatadogMetricSeries:
    """A time series of metric data.

    Attributes:
        metric: Metric name
        display_name: Human-readable metric name
        unit: Metric unit
        scope: Metric scope/tags
        points: List of data points
        expression: Original query expression
    """

    metric: str
    display_name: str
    unit: str | None
    scope: str
    points: list[DatadogMetricPoint]
    expression: str = ""

    @property
    def latest_value(self) -> float | None:
        """Get the most recent value."""
        return self.points[-1].value if self.points else None

    @property
    def average(self) -> float | None:
        """Calculate average value."""
        if not self.points:
            return None
        return sum(p.value for p in self.points) / len(self.points)

    @property
    def max_value(self) -> float | None:
        """Get maximum value."""
        if not self.points:
            return None
        return max(p.value for p in self.points)

    @property
    def min_value(self) -> float | None:
        """Get minimum value."""
        if not self.points:
            return None
        return min(p.value for p in self.points)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "metric": self.metric,
            "display_name": self.display_name,
            "unit": self.unit,
            "scope": self.scope,
            "latest": self.latest_value,
            "average": self.average,
            "max": self.max_value,
            "min": self.min_value,
            "point_count": len(self.points),
        }


@dataclass
class DatadogMetricAnomaly:
    """Represents an anomaly detected in a Datadog metric.

    Attributes:
        metric: Name of the metric
        description: Human-readable description of the anomaly
        current_value: Current metric value
        baseline_value: Expected baseline value
        deviation_percent: Percentage deviation from baseline
        severity: Severity of the anomaly (low, medium, high, critical)
        timestamp: When the anomaly was detected
        tags: Associated metric tags
    """

    metric: str
    description: str
    current_value: float
    baseline_value: float
    deviation_percent: float
    severity: str = "medium"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "metric": self.metric,
            "description": self.description,
            "current_value": self.current_value,
            "baseline_value": self.baseline_value,
            "deviation_percent": self.deviation_percent,
            "severity": self.severity,
            "timestamp": self.timestamp.isoformat(),
            "tags": self.tags,
        }


class MetricQueryRequest(BaseModel):
    """Request model for metric queries.

    Attributes:
        query: Datadog metric query
        start: Start time for query
        end: End time for query
        title: Optional title for the query
    """

    query: str = Field(..., description="Datadog metric query")
    start: datetime | None = Field(
        default=None,
        description="Start time (defaults to 1 hour ago)",
    )
    end: datetime | None = Field(
        default=None,
        description="End time (defaults to now)",
    )
    title: str | None = Field(
        default=None,
        description="Optional query title",
    )


class MetricQueryResponse(BaseModel):
    """Response model for metric queries.

    Attributes:
        query: Original query
        series: List of metric series
        from_timestamp: Start timestamp
        to_timestamp: End timestamp
        status: Query status
        error: Error message if any
    """

    query: str
    series: list[dict[str, Any]] = Field(default_factory=list)
    from_timestamp: int
    to_timestamp: int
    status: str = "ok"
    error: str | None = None


class DatadogQueryBuilder:
    """Builder for Datadog metric queries.

    Provides helper methods to construct common Datadog metric queries
    for Kubernetes workloads.
    """

    @staticmethod
    def kubernetes_cpu_usage(
        namespace: str | None = None,
        pod: str | None = None,
        container: str | None = None,
        aggregation: MetricAggregation = MetricAggregation.AVG,
    ) -> str:
        """Build CPU usage query for Kubernetes workloads.

        Args:
            namespace: Kubernetes namespace filter
            pod: Pod name filter (supports wildcards)
            container: Container name filter
            aggregation: Aggregation function

        Returns:
            Datadog query string
        """
        tags = []
        if namespace:
            tags.append(f"kube_namespace:{namespace}")
        if pod:
            tags.append(f"pod_name:{pod}*")
        if container:
            tags.append(f"container_name:{container}")

        tag_str = ",".join(tags) if tags else "*"
        return f"{aggregation.value}:kubernetes.cpu.usage.total{{{tag_str}}}"

    @staticmethod
    def kubernetes_memory_usage(
        namespace: str | None = None,
        pod: str | None = None,
        container: str | None = None,
        aggregation: MetricAggregation = MetricAggregation.AVG,
    ) -> str:
        """Build memory usage query for Kubernetes workloads.

        Args:
            namespace: Kubernetes namespace filter
            pod: Pod name filter (supports wildcards)
            container: Container name filter
            aggregation: Aggregation function

        Returns:
            Datadog query string
        """
        tags = []
        if namespace:
            tags.append(f"kube_namespace:{namespace}")
        if pod:
            tags.append(f"pod_name:{pod}*")
        if container:
            tags.append(f"container_name:{container}")

        tag_str = ",".join(tags) if tags else "*"
        return f"{aggregation.value}:kubernetes.memory.usage{{{tag_str}}}"

    @staticmethod
    def kubernetes_network_rx(
        namespace: str | None = None,
        pod: str | None = None,
        aggregation: MetricAggregation = MetricAggregation.SUM,
    ) -> str:
        """Build network receive bytes query."""
        tags = []
        if namespace:
            tags.append(f"kube_namespace:{namespace}")
        if pod:
            tags.append(f"pod_name:{pod}*")

        tag_str = ",".join(tags) if tags else "*"
        return f"{aggregation.value}:kubernetes.network.rx_bytes{{{tag_str}}}"

    @staticmethod
    def kubernetes_network_tx(
        namespace: str | None = None,
        pod: str | None = None,
        aggregation: MetricAggregation = MetricAggregation.SUM,
    ) -> str:
        """Build network transmit bytes query."""
        tags = []
        if namespace:
            tags.append(f"kube_namespace:{namespace}")
        if pod:
            tags.append(f"pod_name:{pod}*")

        tag_str = ",".join(tags) if tags else "*"
        return f"{aggregation.value}:kubernetes.network.tx_bytes{{{tag_str}}}"

    @staticmethod
    def kubernetes_pod_restarts(
        namespace: str | None = None,
        pod: str | None = None,
    ) -> str:
        """Build pod restart count query."""
        tags = []
        if namespace:
            tags.append(f"kube_namespace:{namespace}")
        if pod:
            tags.append(f"pod_name:{pod}*")

        tag_str = ",".join(tags) if tags else "*"
        return f"sum:kubernetes.containers.restarts{{{tag_str}}}.as_count()"

    @staticmethod
    def apm_request_rate(
        service: str | None = None,
        env: str | None = None,
        resource: str | None = None,
    ) -> str:
        """Build APM request rate query.

        Args:
            service: Service name filter
            env: Environment filter
            resource: Resource/endpoint filter

        Returns:
            Datadog query string
        """
        tags = []
        if service:
            tags.append(f"service:{service}")
        if env:
            tags.append(f"env:{env}")
        if resource:
            tags.append(f"resource_name:{resource}")

        tag_str = ",".join(tags) if tags else "*"
        return f"sum:trace.http.request.hits{{{tag_str}}}.as_rate()"

    @staticmethod
    def apm_error_rate(
        service: str | None = None,
        env: str | None = None,
    ) -> str:
        """Build APM error rate query."""
        tags = []
        if service:
            tags.append(f"service:{service}")
        if env:
            tags.append(f"env:{env}")

        tag_str = ",".join(tags) if tags else "*"
        return f"sum:trace.http.request.errors{{{tag_str}}}.as_rate()"

    @staticmethod
    def apm_latency_p99(
        service: str | None = None,
        env: str | None = None,
    ) -> str:
        """Build APM P99 latency query."""
        tags = []
        if service:
            tags.append(f"service:{service}")
        if env:
            tags.append(f"env:{env}")

        tag_str = ",".join(tags) if tags else "*"
        return f"p99:trace.http.request.duration{{{tag_str}}}"

    @staticmethod
    def apm_latency_p95(
        service: str | None = None,
        env: str | None = None,
    ) -> str:
        """Build APM P95 latency query."""
        tags = []
        if service:
            tags.append(f"service:{service}")
        if env:
            tags.append(f"env:{env}")

        tag_str = ",".join(tags) if tags else "*"
        return f"p95:trace.http.request.duration{{{tag_str}}}"

    @staticmethod
    def apm_latency_p50(
        service: str | None = None,
        env: str | None = None,
    ) -> str:
        """Build APM P50 latency query."""
        tags = []
        if service:
            tags.append(f"service:{service}")
        if env:
            tags.append(f"env:{env}")

        tag_str = ",".join(tags) if tags else "*"
        return f"p50:trace.http.request.duration{{{tag_str}}}"

    @staticmethod
    def system_cpu(
        host: str | None = None,
        aggregation: MetricAggregation = MetricAggregation.AVG,
    ) -> str:
        """Build system CPU usage query."""
        tag_str = f"host:{host}" if host else "*"
        return f"{aggregation.value}:system.cpu.user{{{tag_str}}}"

    @staticmethod
    def system_memory(
        host: str | None = None,
        aggregation: MetricAggregation = MetricAggregation.AVG,
    ) -> str:
        """Build system memory usage query."""
        tag_str = f"host:{host}" if host else "*"
        return f"{aggregation.value}:system.mem.used{{{tag_str}}}"

    @staticmethod
    def system_disk_usage(
        host: str | None = None,
        device: str | None = None,
    ) -> str:
        """Build system disk usage query."""
        tags = []
        if host:
            tags.append(f"host:{host}")
        if device:
            tags.append(f"device:{device}")

        tag_str = ",".join(tags) if tags else "*"
        return f"avg:system.disk.in_use{{{tag_str}}}"


class DatadogMetricsAnalyzer:
    """Analyzer for Datadog metrics for AI incident analysis.

    This class provides methods to query Datadog metrics and build context
    for AI-powered incident analysis, serving as an alternative or supplement
    to Prometheus.
    """

    def __init__(
        self,
        config: DatadogConfig | None = None,
        anomaly_threshold: float = 50.0,
    ) -> None:
        """Initialize the metrics analyzer.

        Args:
            config: Datadog configuration
            anomaly_threshold: Percentage threshold for anomaly detection
        """
        self.config = config or DatadogConfig()
        self._client: DatadogClient | None = None
        self.anomaly_threshold = anomaly_threshold
        self._logger = logger.bind(component="datadog_metrics_analyzer")

    async def __aenter__(self) -> "DatadogMetricsAnalyzer":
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

    def _parse_series(self, raw_data: dict[str, Any]) -> list[DatadogMetricSeries]:
        """Parse raw Datadog API response into metric series.

        Args:
            raw_data: Raw API response

        Returns:
            List of parsed metric series
        """
        series_list = []

        for series in raw_data.get("series", []):
            points = [
                DatadogMetricPoint(timestamp=p[0] / 1000, value=p[1])
                for p in series.get("pointlist", [])
                if p[1] is not None
            ]

            series_list.append(DatadogMetricSeries(
                metric=series.get("metric", "unknown"),
                display_name=series.get("display_name", series.get("metric", "")),
                unit=series.get("unit", [None, None])[0] if series.get("unit") else None,
                scope=series.get("scope", ""),
                points=points,
                expression=series.get("expression", ""),
            ))

        return series_list

    async def query_metric(
        self,
        query: str,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[DatadogMetricSeries]:
        """Query a single metric from Datadog.

        Args:
            query: Datadog metric query
            start: Start time (defaults to 1 hour ago)
            end: End time (defaults to now)

        Returns:
            List of metric series
        """
        client = self._get_client()

        try:
            raw_data = await client.query_metrics(query, start=start, end=end)
            return self._parse_series(raw_data)
        except DatadogClientError as e:
            self._logger.error(
                "Failed to query metric",
                query=query,
                error=str(e),
            )
            return []

    async def query_multiple_metrics(
        self,
        queries: dict[str, str],
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> dict[str, list[DatadogMetricSeries]]:
        """Query multiple metrics concurrently.

        Args:
            queries: Dictionary of name -> query
            start: Start time
            end: End time

        Returns:
            Dictionary of name -> metric series list
        """
        import asyncio

        results: dict[str, list[DatadogMetricSeries]] = {}

        async def query_one(name: str, query: str) -> tuple[str, list[DatadogMetricSeries]]:
            series = await self.query_metric(query, start=start, end=end)
            return name, series

        tasks = [query_one(name, query) for name, query in queries.items()]
        query_results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in query_results:
            if isinstance(result, Exception):
                self._logger.warning("Query failed", error=str(result))
                continue
            name, series = result
            results[name] = series

        return results

    async def get_incident_metrics(
        self,
        namespace: str | None = None,
        service: str | None = None,
        pod: str | None = None,
        env: str | None = None,
        alert_time: datetime | None = None,
        window: timedelta = timedelta(hours=1),
    ) -> dict[str, Any]:
        """Get comprehensive metrics for incident analysis.

        Args:
            namespace: Kubernetes namespace
            service: Service name
            pod: Pod name
            env: Environment (e.g., "production")
            alert_time: Time of the alert
            window: Time window to analyze

        Returns:
            Dictionary of metric data for AI analysis
        """
        if alert_time is None:
            alert_time = datetime.now(timezone.utc)

        start = alert_time - window
        end = alert_time

        self._logger.info(
            "Fetching incident metrics from Datadog",
            namespace=namespace,
            service=service,
            pod=pod,
            start=start.isoformat(),
            end=end.isoformat(),
        )

        # Build queries
        queries: dict[str, str] = {}

        # Kubernetes metrics
        if namespace or pod:
            queries["cpu"] = DatadogQueryBuilder.kubernetes_cpu_usage(namespace, pod)
            queries["memory"] = DatadogQueryBuilder.kubernetes_memory_usage(namespace, pod)
            queries["network_rx"] = DatadogQueryBuilder.kubernetes_network_rx(namespace, pod)
            queries["network_tx"] = DatadogQueryBuilder.kubernetes_network_tx(namespace, pod)
            queries["pod_restarts"] = DatadogQueryBuilder.kubernetes_pod_restarts(namespace, pod)

        # APM metrics
        if service:
            queries["request_rate"] = DatadogQueryBuilder.apm_request_rate(service, env)
            queries["error_rate"] = DatadogQueryBuilder.apm_error_rate(service, env)
            queries["latency_p50"] = DatadogQueryBuilder.apm_latency_p50(service, env)
            queries["latency_p95"] = DatadogQueryBuilder.apm_latency_p95(service, env)
            queries["latency_p99"] = DatadogQueryBuilder.apm_latency_p99(service, env)

        # Execute queries
        results = await self.query_multiple_metrics(queries, start=start, end=end)

        # Process results
        metrics: dict[str, Any] = {}
        anomalies: list[dict[str, Any]] = []

        for name, series_list in results.items():
            if not series_list:
                continue

            # Take first series for simplicity
            series = series_list[0]

            if name in ["cpu", "memory"]:
                metrics[name] = {
                    "current": self._format_value(series.latest_value, name),
                    "average": self._format_value(series.average, name),
                    "max": self._format_value(series.max_value, name),
                    "min": self._format_value(series.min_value, name),
                }

                # Detect anomalies
                if series.latest_value and series.average and series.average > 0:
                    deviation = ((series.latest_value - series.average) / series.average) * 100
                    if abs(deviation) > self.anomaly_threshold:
                        anomaly = DatadogMetricAnomaly(
                            metric=name,
                            description=f"{name.upper()} is {abs(deviation):.1f}% "
                                        f"{'above' if deviation > 0 else 'below'} average",
                            current_value=series.latest_value,
                            baseline_value=series.average,
                            deviation_percent=deviation,
                            severity="high" if abs(deviation) > 100 else "medium",
                        )
                        anomalies.append(anomaly.to_dict())

            elif name.startswith("network"):
                if "network" not in metrics:
                    metrics["network"] = {}
                key = name.replace("network_", "")
                metrics["network"][key] = self._format_value(series.latest_value, name)

            elif name == "request_rate":
                if "requests" not in metrics:
                    metrics["requests"] = {}
                metrics["requests"]["rate"] = (
                    f"{series.latest_value:.2f}" if series.latest_value else "N/A"
                )

            elif name == "error_rate":
                if "requests" not in metrics:
                    metrics["requests"] = {}
                metrics["requests"]["error_rate"] = (
                    f"{series.latest_value:.2f}" if series.latest_value else "N/A"
                )

                # Detect elevated error rates
                if series.latest_value and series.latest_value > 0.1:
                    anomaly = DatadogMetricAnomaly(
                        metric="error_rate",
                        description=f"Elevated error rate: {series.latest_value:.2f}/s",
                        current_value=series.latest_value,
                        baseline_value=0.0,
                        deviation_percent=100.0,
                        severity="high",
                    )
                    anomalies.append(anomaly.to_dict())

            elif name.startswith("latency"):
                if "latency" not in metrics:
                    metrics["latency"] = {}
                percentile = name.split("_")[1]
                # Convert to milliseconds if in seconds
                ms_value = series.latest_value
                if ms_value and ms_value < 10:  # Likely in seconds
                    ms_value *= 1000
                metrics["latency"][percentile] = f"{ms_value:.2f}" if ms_value else "N/A"

            elif name == "pod_restarts":
                if series.latest_value and series.latest_value > 0:
                    anomaly = DatadogMetricAnomaly(
                        metric="pod_restarts",
                        description=f"Pod has restarted {int(series.latest_value)} times",
                        current_value=series.latest_value,
                        baseline_value=0.0,
                        deviation_percent=100.0,
                        severity="high" if series.latest_value > 3 else "medium",
                    )
                    anomalies.append(anomaly.to_dict())

        metrics["anomalies"] = anomalies
        metrics["source"] = "datadog"
        metrics["query_window"] = {
            "start": start.isoformat(),
            "end": end.isoformat(),
        }

        return metrics

    def _format_value(
        self,
        value: float | None,
        metric_type: str,
    ) -> str:
        """Format a metric value for display.

        Args:
            value: Raw metric value
            metric_type: Type of metric for formatting

        Returns:
            Formatted string
        """
        if value is None:
            return "N/A"

        if "memory" in metric_type:
            # Convert bytes to human-readable
            if value >= 1024 ** 3:
                return f"{value / (1024 ** 3):.2f}Gi"
            elif value >= 1024 ** 2:
                return f"{value / (1024 ** 2):.2f}Mi"
            elif value >= 1024:
                return f"{value / 1024:.2f}Ki"
            return f"{value:.0f}B"

        elif "cpu" in metric_type:
            # CPU is typically in cores or percentage
            if value < 1:
                return f"{value * 1000:.0f}m"
            return f"{value:.2f}"

        elif "network" in metric_type:
            # Convert bytes/sec to human-readable
            if value >= 1024 ** 2:
                return f"{value / (1024 ** 2):.2f}MB/s"
            elif value >= 1024:
                return f"{value / 1024:.2f}KB/s"
            return f"{value:.0f}B/s"

        return f"{value:.2f}"

    async def detect_anomalies(
        self,
        queries: dict[str, str],
        window: timedelta = timedelta(hours=1),
        threshold: float | None = None,
    ) -> list[DatadogMetricAnomaly]:
        """Detect anomalies across multiple metrics.

        Args:
            queries: Dictionary of name -> query
            window: Time window to analyze
            threshold: Custom anomaly threshold (uses instance default if None)

        Returns:
            List of detected anomalies
        """
        threshold = threshold or self.anomaly_threshold
        end = datetime.now(timezone.utc)
        start = end - window

        results = await self.query_multiple_metrics(queries, start=start, end=end)
        anomalies: list[DatadogMetricAnomaly] = []

        for name, series_list in results.items():
            if not series_list:
                continue

            for series in series_list:
                if len(series.points) < 2:
                    continue

                current = series.latest_value
                avg = series.average

                if current is None or avg is None or avg == 0:
                    continue

                deviation = ((current - avg) / avg) * 100

                if abs(deviation) > threshold:
                    severity = "low"
                    if abs(deviation) > 100:
                        severity = "high"
                    elif abs(deviation) > 200:
                        severity = "critical"
                    elif abs(deviation) > 50:
                        severity = "medium"

                    anomaly = DatadogMetricAnomaly(
                        metric=name,
                        description=f"{name} is {abs(deviation):.1f}% "
                                    f"{'above' if deviation > 0 else 'below'} average",
                        current_value=current,
                        baseline_value=avg,
                        deviation_percent=deviation,
                        severity=severity,
                        tags=[f"scope:{series.scope}"] if series.scope else [],
                    )
                    anomalies.append(anomaly)

        return anomalies

    async def compare_to_baseline(
        self,
        namespace: str | None = None,
        service: str | None = None,
        current_time: datetime | None = None,
        baseline_offset: timedelta = timedelta(days=7),
    ) -> dict[str, dict[str, Any]]:
        """Compare current metrics to historical baseline.

        Args:
            namespace: Kubernetes namespace
            service: Service name
            current_time: Current time (defaults to now)
            baseline_offset: How far back to look for baseline

        Returns:
            Dictionary of metric comparisons
        """
        if current_time is None:
            current_time = datetime.now(timezone.utc)

        # Current metrics (last 15 minutes)
        current_window = timedelta(minutes=15)
        current_metrics = await self.get_incident_metrics(
            namespace=namespace,
            service=service,
            alert_time=current_time,
            window=current_window,
        )

        # Baseline metrics (same time last week)
        baseline_time = current_time - baseline_offset
        baseline_metrics = await self.get_incident_metrics(
            namespace=namespace,
            service=service,
            alert_time=baseline_time,
            window=current_window,
        )

        # Compare
        comparisons: dict[str, dict[str, Any]] = {}

        for metric_type in ["cpu", "memory", "latency", "requests"]:
            current = current_metrics.get(metric_type, {})
            baseline = baseline_metrics.get(metric_type, {})

            if current and baseline:
                comparisons[metric_type] = {
                    "current": current,
                    "baseline": baseline,
                    "baseline_time": baseline_time.isoformat(),
                }

        return comparisons

    async def health_check(self) -> bool:
        """Check if Datadog is accessible.

        Returns:
            True if healthy, False otherwise
        """
        try:
            client = self._get_client()
            return await client.health_check()
        except Exception as e:
            self._logger.error("Health check failed", error=str(e))
            return False
