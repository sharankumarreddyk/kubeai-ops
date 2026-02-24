"""Prometheus metrics analyzer for incident context building."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

import aiohttp


class MetricType(str, Enum):
    """Types of metrics to analyze."""

    CPU = "cpu"
    MEMORY = "memory"
    NETWORK = "network"
    REQUESTS = "requests"
    ERRORS = "errors"
    LATENCY = "latency"
    DATABASE = "database"
    QUEUE = "queue"


@dataclass
class MetricAnomaly:
    """Represents an anomaly detected in a metric.

    Attributes:
        metric: Name of the metric
        description: Human-readable description of the anomaly
        current_value: Current metric value
        baseline_value: Expected baseline value
        deviation_percent: Percentage deviation from baseline
        severity: Severity of the anomaly (low, medium, high)
        timestamp: When the anomaly was detected
    """

    metric: str
    description: str
    current_value: float
    baseline_value: float
    deviation_percent: float
    severity: str = "medium"
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "metric": self.metric,
            "description": self.description,
            "current_value": self.current_value,
            "baseline_value": self.baseline_value,
            "deviation_percent": self.deviation_percent,
            "severity": self.severity,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class MetricQueryResult:
    """Result of a Prometheus query.

    Attributes:
        metric_name: Name of the queried metric
        values: List of (timestamp, value) tuples
        labels: Labels associated with the metric
        query: The PromQL query used
    """

    metric_name: str
    values: List[Tuple[float, float]]
    labels: Dict[str, str] = field(default_factory=dict)
    query: str = ""

    def current(self) -> Optional[float]:
        """Get the most recent value."""
        return self.values[-1][1] if self.values else None

    def average(self) -> Optional[float]:
        """Calculate average value."""
        if not self.values:
            return None
        return sum(v for _, v in self.values) / len(self.values)

    def max(self) -> Optional[float]:
        """Get maximum value."""
        if not self.values:
            return None
        return max(v for _, v in self.values)

    def min(self) -> Optional[float]:
        """Get minimum value."""
        if not self.values:
            return None
        return min(v for _, v in self.values)


@dataclass
class MetricsAnalyzerConfig:
    """Configuration for the metrics analyzer.

    Attributes:
        prometheus_url: Base URL for Prometheus API
        timeout: HTTP request timeout in seconds
        default_window: Default time window for queries
        anomaly_threshold: Percentage threshold for anomaly detection
        max_retries: Maximum number of retries for failed queries
    """

    prometheus_url: str = "http://prometheus:9090"
    timeout: float = 30.0
    default_window: timedelta = timedelta(hours=1)
    anomaly_threshold: float = 50.0  # 50% deviation
    max_retries: int = 3


class PromQLBuilder:
    """Builder for PromQL queries."""

    @staticmethod
    def cpu_usage(
        namespace: str,
        pod: Optional[str] = None,
        container: Optional[str] = None,
    ) -> str:
        """Build CPU usage query.

        Args:
            namespace: Kubernetes namespace
            pod: Optional pod name filter
            container: Optional container name filter

        Returns:
            PromQL query string
        """
        labels = [f'namespace="{namespace}"']
        if pod:
            labels.append(f'pod=~"{pod}.*"')
        if container:
            labels.append(f'container="{container}"')

        label_str = ", ".join(labels)
        return f'sum(rate(container_cpu_usage_seconds_total{{{label_str}}}[5m])) by (pod, container)'

    @staticmethod
    def memory_usage(
        namespace: str,
        pod: Optional[str] = None,
        container: Optional[str] = None,
    ) -> str:
        """Build memory usage query.

        Args:
            namespace: Kubernetes namespace
            pod: Optional pod name filter
            container: Optional container name filter

        Returns:
            PromQL query string
        """
        labels = [f'namespace="{namespace}"']
        if pod:
            labels.append(f'pod=~"{pod}.*"')
        if container:
            labels.append(f'container="{container}"')

        label_str = ", ".join(labels)
        return f'sum(container_memory_working_set_bytes{{{label_str}}}) by (pod, container)'

    @staticmethod
    def memory_limit(
        namespace: str,
        pod: Optional[str] = None,
        container: Optional[str] = None,
    ) -> str:
        """Build memory limit query."""
        labels = [f'namespace="{namespace}"']
        if pod:
            labels.append(f'pod=~"{pod}.*"')
        if container:
            labels.append(f'container="{container}"')

        label_str = ", ".join(labels)
        return f'sum(container_spec_memory_limit_bytes{{{label_str}}}) by (pod, container)'

    @staticmethod
    def request_rate(
        namespace: str,
        service: Optional[str] = None,
    ) -> str:
        """Build request rate query.

        Args:
            namespace: Kubernetes namespace
            service: Optional service name filter

        Returns:
            PromQL query string
        """
        labels = [f'namespace="{namespace}"']
        if service:
            labels.append(f'service=~"{service}.*"')

        label_str = ", ".join(labels)
        return f'sum(rate(http_requests_total{{{label_str}}}[5m])) by (service, status_code)'

    @staticmethod
    def error_rate(
        namespace: str,
        service: Optional[str] = None,
    ) -> str:
        """Build error rate query.

        Args:
            namespace: Kubernetes namespace
            service: Optional service name filter

        Returns:
            PromQL query string
        """
        labels = [f'namespace="{namespace}"']
        if service:
            labels.append(f'service=~"{service}.*"')

        label_str = ", ".join(labels)
        return f'sum(rate(http_requests_total{{{label_str}, status_code=~"5.."}}[5m])) by (service)'

    @staticmethod
    def latency_p99(
        namespace: str,
        service: Optional[str] = None,
    ) -> str:
        """Build P99 latency query.

        Args:
            namespace: Kubernetes namespace
            service: Optional service name filter

        Returns:
            PromQL query string
        """
        labels = [f'namespace="{namespace}"']
        if service:
            labels.append(f'service=~"{service}.*"')

        label_str = ", ".join(labels)
        return f'histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket{{{label_str}}}[5m])) by (le, service))'

    @staticmethod
    def latency_p95(
        namespace: str,
        service: Optional[str] = None,
    ) -> str:
        """Build P95 latency query."""
        labels = [f'namespace="{namespace}"']
        if service:
            labels.append(f'service=~"{service}.*"')

        label_str = ", ".join(labels)
        return f'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{{{label_str}}}[5m])) by (le, service))'

    @staticmethod
    def latency_p50(
        namespace: str,
        service: Optional[str] = None,
    ) -> str:
        """Build P50 latency query."""
        labels = [f'namespace="{namespace}"']
        if service:
            labels.append(f'service=~"{service}.*"')

        label_str = ", ".join(labels)
        return f'histogram_quantile(0.50, sum(rate(http_request_duration_seconds_bucket{{{label_str}}}[5m])) by (le, service))'

    @staticmethod
    def network_rx_bytes(
        namespace: str,
        pod: Optional[str] = None,
    ) -> str:
        """Build network receive bytes query."""
        labels = [f'namespace="{namespace}"']
        if pod:
            labels.append(f'pod=~"{pod}.*"')

        label_str = ", ".join(labels)
        return f'sum(rate(container_network_receive_bytes_total{{{label_str}}}[5m])) by (pod)'

    @staticmethod
    def network_tx_bytes(
        namespace: str,
        pod: Optional[str] = None,
    ) -> str:
        """Build network transmit bytes query."""
        labels = [f'namespace="{namespace}"']
        if pod:
            labels.append(f'pod=~"{pod}.*"')

        label_str = ", ".join(labels)
        return f'sum(rate(container_network_transmit_bytes_total{{{label_str}}}[5m])) by (pod)'

    @staticmethod
    def network_errors(
        namespace: str,
        pod: Optional[str] = None,
    ) -> str:
        """Build network errors query."""
        labels = [f'namespace="{namespace}"']
        if pod:
            labels.append(f'pod=~"{pod}.*"')

        label_str = ", ".join(labels)
        return f'sum(rate(container_network_receive_errors_total{{{label_str}}}[5m]) + rate(container_network_transmit_errors_total{{{label_str}}}[5m])) by (pod)'

    @staticmethod
    def database_connections(
        namespace: str,
        database: Optional[str] = None,
    ) -> str:
        """Build database connection count query."""
        labels = [f'namespace="{namespace}"']
        if database:
            labels.append(f'database=~"{database}.*"')

        label_str = ", ".join(labels)
        return f'sum(pg_stat_activity_count{{{label_str}}}) by (database, state)'

    @staticmethod
    def database_query_time(
        namespace: str,
        database: Optional[str] = None,
    ) -> str:
        """Build database query time query."""
        labels = [f'namespace="{namespace}"']
        if database:
            labels.append(f'database=~"{database}.*"')

        label_str = ", ".join(labels)
        return f'avg(rate(pg_stat_statements_mean_time_seconds{{{label_str}}}[5m])) by (database)'

    @staticmethod
    def queue_depth(
        namespace: str,
        queue: Optional[str] = None,
    ) -> str:
        """Build queue depth query."""
        labels = [f'namespace="{namespace}"']
        if queue:
            labels.append(f'queue=~"{queue}.*"')

        label_str = ", ".join(labels)
        return f'sum(rabbitmq_queue_messages{{{label_str}}}) by (queue)'

    @staticmethod
    def queue_processing_rate(
        namespace: str,
        queue: Optional[str] = None,
    ) -> str:
        """Build queue processing rate query."""
        labels = [f'namespace="{namespace}"']
        if queue:
            labels.append(f'queue=~"{queue}.*"')

        label_str = ", ".join(labels)
        return f'sum(rate(rabbitmq_queue_messages_delivered_total{{{label_str}}}[5m])) by (queue)'

    @staticmethod
    def pod_restarts(
        namespace: str,
        pod: Optional[str] = None,
    ) -> str:
        """Build pod restart count query."""
        labels = [f'namespace="{namespace}"']
        if pod:
            labels.append(f'pod=~"{pod}.*"')

        label_str = ", ".join(labels)
        return f'sum(kube_pod_container_status_restarts_total{{{label_str}}}) by (pod, container)'


class MetricsAnalyzer:
    """Analyzes Prometheus metrics for incident context.

    This class queries Prometheus to build context around incidents,
    detect anomalies, and identify correlated metric spikes.
    """

    def __init__(
        self,
        config: Optional[MetricsAnalyzerConfig] = None,
    ) -> None:
        """Initialize the metrics analyzer.

        Args:
            config: Analyzer configuration
        """
        self.config = config or MetricsAnalyzerConfig()
        self._session: Optional[aiohttp.ClientSession] = None
        self._logger = self._get_logger()

    def _get_logger(self) -> Any:
        """Get a logger instance."""
        try:
            from .utils.logging import get_logger
            return get_logger(__name__)
        except ImportError:
            import logging
            return logging.getLogger(__name__)

    @property
    def session(self) -> aiohttp.ClientSession:
        """Get or create HTTP session."""
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self.config.timeout)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self) -> None:
        """Close the HTTP session."""
        if self._session is not None and not self._session.closed:
            await self._session.close()

    async def _query_prometheus(
        self,
        query: str,
        time: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Execute an instant query against Prometheus.

        Args:
            query: PromQL query
            time: Optional evaluation time

        Returns:
            List of metric results
        """
        url = f"{self.config.prometheus_url}/api/v1/query"
        params = {"query": query}
        if time:
            params["time"] = time.timestamp()

        for attempt in range(self.config.max_retries):
            try:
                async with self.session.get(url, params=params) as response:
                    if response.status == 200:
                        data = await response.json()
                        if data.get("status") == "success":
                            return data.get("data", {}).get("result", [])
                    elif response.status == 400:
                        error_text = await response.text()
                        self._logger.warning(
                            "Invalid Prometheus query",
                            query=query,
                            error=error_text,
                        )
                        return []

                    self._logger.warning(
                        "Prometheus query failed",
                        query=query,
                        status=response.status,
                        attempt=attempt + 1,
                    )

            except asyncio.TimeoutError:
                self._logger.warning(
                    "Prometheus query timeout",
                    query=query,
                    attempt=attempt + 1,
                )
            except aiohttp.ClientError as e:
                self._logger.warning(
                    "Prometheus client error",
                    query=query,
                    error=str(e),
                    attempt=attempt + 1,
                )

            if attempt < self.config.max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))

        return []

    async def _query_range(
        self,
        query: str,
        start: datetime,
        end: datetime,
        step: str = "60s",
    ) -> List[Dict[str, Any]]:
        """Execute a range query against Prometheus.

        Args:
            query: PromQL query
            start: Start time
            end: End time
            step: Query resolution step

        Returns:
            List of metric results with time series
        """
        url = f"{self.config.prometheus_url}/api/v1/query_range"
        params = {
            "query": query,
            "start": start.timestamp(),
            "end": end.timestamp(),
            "step": step,
        }

        for attempt in range(self.config.max_retries):
            try:
                async with self.session.get(url, params=params) as response:
                    if response.status == 200:
                        data = await response.json()
                        if data.get("status") == "success":
                            return data.get("data", {}).get("result", [])

                    self._logger.warning(
                        "Prometheus range query failed",
                        query=query,
                        status=response.status,
                        attempt=attempt + 1,
                    )

            except asyncio.TimeoutError:
                self._logger.warning(
                    "Prometheus range query timeout",
                    query=query,
                    attempt=attempt + 1,
                )
            except aiohttp.ClientError as e:
                self._logger.warning(
                    "Prometheus range client error",
                    query=query,
                    error=str(e),
                    attempt=attempt + 1,
                )

            if attempt < self.config.max_retries - 1:
                await asyncio.sleep(1.0 * (attempt + 1))

        return []

    def _parse_query_result(
        self,
        result: List[Dict[str, Any]],
        metric_name: str,
        query: str,
    ) -> List[MetricQueryResult]:
        """Parse Prometheus query results.

        Args:
            result: Raw query result
            metric_name: Name for the metric
            query: Original query string

        Returns:
            List of parsed MetricQueryResult objects
        """
        parsed = []
        for item in result:
            labels = item.get("metric", {})
            values = []

            # Handle instant query result
            if "value" in item:
                ts, val = item["value"]
                try:
                    values.append((float(ts), float(val)))
                except (ValueError, TypeError):
                    pass

            # Handle range query result
            elif "values" in item:
                for ts, val in item["values"]:
                    try:
                        values.append((float(ts), float(val)))
                    except (ValueError, TypeError):
                        pass

            if values:
                parsed.append(MetricQueryResult(
                    metric_name=metric_name,
                    values=values,
                    labels=labels,
                    query=query,
                ))

        return parsed

    async def get_incident_metrics(
        self,
        namespace: str,
        service: Optional[str] = None,
        pod: Optional[str] = None,
        alert_time: Optional[datetime] = None,
        window: Optional[timedelta] = None,
    ) -> Dict[str, Any]:
        """Get comprehensive metrics for an incident.

        Args:
            namespace: Kubernetes namespace
            service: Optional service name
            pod: Optional pod name
            alert_time: Time of the alert (defaults to now)
            window: Time window to analyze (defaults to config.default_window)

        Returns:
            Dictionary of metric data for AI analysis
        """
        if alert_time is None:
            alert_time = datetime.utcnow()
        if window is None:
            window = self.config.default_window

        start = alert_time - window
        end = alert_time

        self._logger.info(
            "Fetching incident metrics",
            namespace=namespace,
            service=service,
            pod=pod,
            start=start.isoformat(),
            end=end.isoformat(),
        )

        # Build and execute queries in parallel
        queries = {
            "cpu": PromQLBuilder.cpu_usage(namespace, pod),
            "memory": PromQLBuilder.memory_usage(namespace, pod),
            "memory_limit": PromQLBuilder.memory_limit(namespace, pod),
            "network_rx": PromQLBuilder.network_rx_bytes(namespace, pod),
            "network_tx": PromQLBuilder.network_tx_bytes(namespace, pod),
            "network_errors": PromQLBuilder.network_errors(namespace, pod),
            "request_rate": PromQLBuilder.request_rate(namespace, service),
            "error_rate": PromQLBuilder.error_rate(namespace, service),
            "latency_p50": PromQLBuilder.latency_p50(namespace, service),
            "latency_p95": PromQLBuilder.latency_p95(namespace, service),
            "latency_p99": PromQLBuilder.latency_p99(namespace, service),
            "pod_restarts": PromQLBuilder.pod_restarts(namespace, pod),
        }

        # Execute all queries concurrently
        tasks = [
            self._query_range(query, start, end)
            for query in queries.values()
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        metrics: Dict[str, Any] = {}
        anomalies: List[Dict[str, Any]] = []
        baseline_comparison: Dict[str, Dict[str, Any]] = {}

        query_names = list(queries.keys())
        for i, result in enumerate(results):
            name = query_names[i]

            if isinstance(result, Exception):
                self._logger.warning(f"Query {name} failed: {result}")
                continue

            parsed = self._parse_query_result(result, name, queries[name])
            if parsed:
                # Take first result for simplicity
                metric = parsed[0]
                current = metric.current()
                average = metric.average()
                max_val = metric.max()

                if name in ["cpu", "memory"]:
                    # Resource metrics
                    metrics[name.split("_")[0]] = {
                        "current": self._format_value(current, name),
                        "average": self._format_value(average, name),
                        "max": self._format_value(max_val, name),
                    }

                    # Detect anomalies for resources
                    if current and average and average > 0:
                        deviation = ((current - average) / average) * 100
                        if abs(deviation) > self.config.anomaly_threshold:
                            anomalies.append(MetricAnomaly(
                                metric=name,
                                description=f"{name.upper()} is {abs(deviation):.1f}% {'above' if deviation > 0 else 'below'} average",
                                current_value=current,
                                baseline_value=average,
                                deviation_percent=deviation,
                                severity="high" if abs(deviation) > 100 else "medium",
                            ).to_dict())

                            baseline_comparison[name] = {
                                "current": current,
                                "baseline": average,
                                "deviation_percent": deviation,
                            }

                elif name == "memory_limit":
                    if "memory" in metrics and current:
                        metrics["memory"]["limit"] = self._format_value(current, "memory")

                elif name.startswith("network"):
                    if "network" not in metrics:
                        metrics["network"] = {}
                    key = name.replace("network_", "")
                    metrics["network"][key] = self._format_value(current, name)

                elif name == "request_rate":
                    metrics["requests"] = {
                        "rate": f"{current:.2f}" if current else "N/A",
                    }

                elif name == "error_rate":
                    if "requests" in metrics:
                        metrics["requests"]["error_rate"] = f"{current:.2f}" if current else "N/A"
                    else:
                        metrics["requests"] = {"error_rate": f"{current:.2f}" if current else "N/A"}

                    # Detect elevated error rates
                    if current and current > 0.1:  # More than 0.1 errors/sec
                        anomalies.append(MetricAnomaly(
                            metric="error_rate",
                            description=f"Elevated error rate: {current:.2f}/s",
                            current_value=current,
                            baseline_value=0.0,
                            deviation_percent=100.0,
                            severity="high",
                        ).to_dict())

                elif name.startswith("latency"):
                    if "latency" not in metrics:
                        metrics["latency"] = {}
                    percentile = name.split("_")[1]
                    # Convert to milliseconds
                    ms_value = (current * 1000) if current else None
                    metrics["latency"][percentile] = f"{ms_value:.2f}" if ms_value else "N/A"

                elif name == "pod_restarts":
                    if current and current > 0:
                        anomalies.append(MetricAnomaly(
                            metric="pod_restarts",
                            description=f"Pod has restarted {int(current)} times",
                            current_value=current,
                            baseline_value=0.0,
                            deviation_percent=100.0,
                            severity="high" if current > 3 else "medium",
                        ).to_dict())

        metrics["anomalies"] = anomalies
        metrics["baseline_comparison"] = baseline_comparison

        return metrics

    def _format_value(
        self,
        value: Optional[float],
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
            # Convert to millicores
            return f"{value * 1000:.0f}m"

        elif "network" in metric_type and "error" not in metric_type:
            # Convert bytes/sec to human-readable
            if value >= 1024 ** 2:
                return f"{value / (1024 ** 2):.2f}MB/s"
            elif value >= 1024:
                return f"{value / 1024:.2f}KB/s"
            return f"{value:.0f}B/s"

        return f"{value:.2f}"

    async def detect_correlated_spikes(
        self,
        namespace: str,
        alert_time: datetime,
        window: timedelta = timedelta(minutes=30),
    ) -> List[Dict[str, Any]]:
        """Detect metrics that spiked around the alert time.

        Args:
            namespace: Kubernetes namespace
            alert_time: Time of the alert
            window: Time window to analyze

        Returns:
            List of correlated metric spikes
        """
        start = alert_time - window
        end = alert_time + timedelta(minutes=5)

        # Query key metrics
        queries = {
            "cpu": f'sum(rate(container_cpu_usage_seconds_total{{namespace="{namespace}"}}[5m])) by (pod)',
            "memory": f'sum(container_memory_working_set_bytes{{namespace="{namespace}"}}) by (pod)',
            "errors": f'sum(rate(http_requests_total{{namespace="{namespace}", status_code=~"5.."}}[5m])) by (service)',
        }

        spikes = []

        for metric_name, query in queries.items():
            result = await self._query_range(query, start, end, step="60s")
            parsed = self._parse_query_result(result, metric_name, query)

            for metric in parsed:
                if len(metric.values) < 5:
                    continue

                # Calculate statistics
                values = [v for _, v in metric.values]
                avg = sum(values) / len(values)
                std = (sum((v - avg) ** 2 for v in values) / len(values)) ** 0.5

                # Detect spike (value > 2 std deviations above mean)
                if std > 0:
                    max_val = max(values)
                    z_score = (max_val - avg) / std

                    if z_score > 2:
                        spikes.append({
                            "metric": metric_name,
                            "labels": metric.labels,
                            "max_value": max_val,
                            "average": avg,
                            "z_score": z_score,
                            "severity": "high" if z_score > 3 else "medium",
                        })

        return spikes

    async def compare_to_baseline(
        self,
        namespace: str,
        service: Optional[str] = None,
        current_time: Optional[datetime] = None,
        baseline_window: timedelta = timedelta(days=7),
    ) -> Dict[str, Dict[str, Any]]:
        """Compare current metrics to historical baseline.

        Args:
            namespace: Kubernetes namespace
            service: Optional service name
            current_time: Current time (defaults to now)
            baseline_window: Window for baseline calculation

        Returns:
            Dictionary of metric comparisons
        """
        if current_time is None:
            current_time = datetime.utcnow()

        # Get current values
        current_metrics = await self.get_incident_metrics(
            namespace=namespace,
            service=service,
            alert_time=current_time,
            window=timedelta(minutes=15),
        )

        # Get baseline values (same time last week)
        baseline_time = current_time - baseline_window
        baseline_metrics = await self.get_incident_metrics(
            namespace=namespace,
            service=service,
            alert_time=baseline_time,
            window=timedelta(minutes=15),
        )

        # Compare metrics
        comparisons = {}
        for metric_type in ["cpu", "memory", "latency"]:
            current = current_metrics.get(metric_type, {})
            baseline = baseline_metrics.get(metric_type, {})

            if current and baseline:
                comparisons[metric_type] = {
                    "current": current,
                    "baseline": baseline,
                    "status": "similar",  # Could be enhanced with actual comparison
                }

        return comparisons

    async def health_check(self) -> bool:
        """Check if Prometheus is accessible.

        Returns:
            True if healthy, False otherwise
        """
        try:
            async with self.session.get(
                f"{self.config.prometheus_url}/api/v1/status/buildinfo"
            ) as response:
                return response.status == 200
        except Exception as e:
            self._logger.error("Prometheus health check failed", error=str(e))
            return False
