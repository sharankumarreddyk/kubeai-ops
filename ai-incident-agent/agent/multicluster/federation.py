"""Federated queries across multiple Kubernetes clusters.

This module provides functionality for executing queries (Prometheus, Loki)
across multiple clusters in parallel and aggregating results.
"""

import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from .models import (
    ClusterQueryResult,
    ClusterStatus,
    FederatedQuery,
    FederatedResult,
    RegisteredCluster,
)
from .registry import ClusterRegistry, get_registry

try:
    from ..utils.logging import get_logger
except ImportError:
    import logging
    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)

logger = get_logger(__name__)


class FederatedQueryError(Exception):
    """Base exception for federated query errors."""

    pass


class NoAvailableClustersError(FederatedQueryError):
    """Raised when no clusters are available for querying."""

    pass


class FederatedQueryExecutor:
    """Executor for federated queries across multiple clusters.

    Provides parallel query execution, result aggregation, and
    graceful handling of partial failures.

    Attributes:
        registry: Cluster registry for accessing cluster information
        default_timeout: Default query timeout in seconds
        max_parallel: Maximum parallel queries to execute
    """

    def __init__(
        self,
        registry: ClusterRegistry | None = None,
        default_timeout: int = 30,
        max_parallel: int = 10,
    ) -> None:
        """Initialize the federated query executor.

        Args:
            registry: Cluster registry (uses global if not provided)
            default_timeout: Default query timeout in seconds
            max_parallel: Maximum parallel queries
        """
        self._registry = registry
        self._default_timeout = default_timeout
        self._max_parallel = max_parallel
        self._http_client: httpx.AsyncClient | None = None

    @property
    def registry(self) -> ClusterRegistry:
        """Get the cluster registry."""
        if self._registry is None:
            self._registry = get_registry()
        return self._registry

    @property
    def http_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._default_timeout),
                follow_redirects=True,
            )
        return self._http_client

    def _get_target_clusters(
        self,
        query: FederatedQuery,
    ) -> list[RegisteredCluster]:
        """Get target clusters for a query.

        Args:
            query: The federated query

        Returns:
            List of clusters to query
        """
        if query.clusters:
            # Specific clusters requested
            clusters = []
            for name in query.clusters:
                cluster = self.registry.get_or_none(name)
                if cluster and cluster.is_available:
                    clusters.append(cluster)
            return clusters

        # Filter by labels if provided
        if query.labels:
            return self.registry.list_clusters(
                labels=query.labels,
                enabled_only=True,
            )

        # Return all available clusters
        return self.registry.get_available_clusters()

    async def execute(
        self,
        query: FederatedQuery,
    ) -> FederatedResult:
        """Execute a federated query across multiple clusters.

        Args:
            query: The federated query to execute

        Returns:
            Aggregated results from all clusters

        Raises:
            NoAvailableClustersError: If no clusters are available
        """
        start_time = time.monotonic()
        clusters = self._get_target_clusters(query)

        if not clusters:
            raise NoAvailableClustersError(
                "No available clusters match the query criteria"
            )

        logger.info(
            "Executing federated query",
            query_type=query.query_type,
            cluster_count=len(clusters),
            clusters=[c.name for c in clusters],
        )

        # Execute queries in parallel with semaphore for rate limiting
        semaphore = asyncio.Semaphore(self._max_parallel)
        tasks = [
            self._query_cluster_with_semaphore(semaphore, cluster, query)
            for cluster in clusters
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        cluster_results: list[ClusterQueryResult] = []
        aggregated_data: list[dict[str, Any]] = []
        successful = 0
        failed = 0

        for cluster, result in zip(clusters, results):
            if isinstance(result, Exception):
                cluster_results.append(ClusterQueryResult(
                    cluster_name=cluster.name,
                    success=False,
                    error=str(result),
                ))
                failed += 1
                if query.fail_fast:
                    break
            else:
                cluster_results.append(result)
                if result.success:
                    successful += 1
                    # Add cluster label to each result
                    for item in result.data:
                        labeled_item = item.copy()
                        if "metric" in labeled_item:
                            labeled_item["metric"] = {
                                **labeled_item.get("metric", {}),
                                "__cluster__": cluster.name,
                            }
                        else:
                            labeled_item["__cluster__"] = cluster.name
                        aggregated_data.append(labeled_item)
                else:
                    failed += 1

        execution_time = (time.monotonic() - start_time) * 1000

        logger.info(
            "Federated query completed",
            successful=successful,
            failed=failed,
            execution_time_ms=execution_time,
        )

        return FederatedResult(
            query=query,
            results=cluster_results,
            total_clusters=len(clusters),
            successful_clusters=successful,
            failed_clusters=failed,
            aggregated_data=aggregated_data,
            execution_time_ms=execution_time,
        )

    async def _query_cluster_with_semaphore(
        self,
        semaphore: asyncio.Semaphore,
        cluster: RegisteredCluster,
        query: FederatedQuery,
    ) -> ClusterQueryResult:
        """Execute query on a cluster with semaphore rate limiting.

        Args:
            semaphore: Semaphore for rate limiting
            cluster: Target cluster
            query: Query to execute

        Returns:
            Query result
        """
        async with semaphore:
            return await self._query_cluster(cluster, query)

    async def _query_cluster(
        self,
        cluster: RegisteredCluster,
        query: FederatedQuery,
    ) -> ClusterQueryResult:
        """Execute a query on a single cluster.

        Args:
            cluster: Target cluster
            query: Query to execute

        Returns:
            Query result
        """
        start_time = time.monotonic()

        try:
            if query.query_type == "prometheus":
                data = await self._query_prometheus(cluster, query)
            elif query.query_type == "loki":
                data = await self._query_loki(cluster, query)
            else:
                raise FederatedQueryError(
                    f"Unknown query type: {query.query_type}"
                )

            latency = (time.monotonic() - start_time) * 1000

            return ClusterQueryResult(
                cluster_name=cluster.name,
                success=True,
                data=data,
                latency_ms=latency,
            )

        except Exception as e:
            latency = (time.monotonic() - start_time) * 1000

            logger.warning(
                "Cluster query failed",
                cluster_name=cluster.name,
                error=str(e),
            )

            return ClusterQueryResult(
                cluster_name=cluster.name,
                success=False,
                error=str(e),
                latency_ms=latency,
            )

    async def _query_prometheus(
        self,
        cluster: RegisteredCluster,
        query: FederatedQuery,
    ) -> list[dict[str, Any]]:
        """Execute a Prometheus query on a cluster.

        Args:
            cluster: Target cluster
            query: Query to execute

        Returns:
            Query results
        """
        if not cluster.config.prometheus_url:
            raise FederatedQueryError(
                f"Cluster '{cluster.name}' has no Prometheus URL configured"
            )

        base_url = cluster.config.prometheus_url.rstrip("/")

        if query.start_time and query.end_time:
            # Range query
            url = f"{base_url}/api/v1/query_range"
            params = {
                "query": query.query,
                "start": query.start_time.timestamp(),
                "end": query.end_time.timestamp(),
                "step": query.step,
            }
        else:
            # Instant query
            url = f"{base_url}/api/v1/query"
            params = {"query": query.query}
            if query.end_time:
                params["time"] = query.end_time.timestamp()

        response = await self.http_client.get(
            url,
            params=params,
            timeout=query.timeout_seconds,
        )

        if response.status_code != 200:
            raise FederatedQueryError(
                f"Prometheus query failed with status {response.status_code}"
            )

        data = response.json()
        if data.get("status") != "success":
            error = data.get("error", "Unknown error")
            raise FederatedQueryError(f"Prometheus query error: {error}")

        results = data.get("data", {}).get("result", [])

        # Apply limit
        if query.limit and len(results) > query.limit:
            results = results[:query.limit]

        return results

    async def _query_loki(
        self,
        cluster: RegisteredCluster,
        query: FederatedQuery,
    ) -> list[dict[str, Any]]:
        """Execute a Loki query on a cluster.

        Args:
            cluster: Target cluster
            query: Query to execute

        Returns:
            Query results
        """
        if not cluster.config.loki_url:
            raise FederatedQueryError(
                f"Cluster '{cluster.name}' has no Loki URL configured"
            )

        base_url = cluster.config.loki_url.rstrip("/")

        if query.start_time and query.end_time:
            # Range query
            url = f"{base_url}/loki/api/v1/query_range"
            params = {
                "query": query.query,
                "start": int(query.start_time.timestamp() * 1e9),  # Nanoseconds
                "end": int(query.end_time.timestamp() * 1e9),
                "limit": query.limit,
            }
        else:
            # Instant query
            url = f"{base_url}/loki/api/v1/query"
            params = {
                "query": query.query,
                "limit": query.limit,
            }
            if query.end_time:
                params["time"] = int(query.end_time.timestamp() * 1e9)

        response = await self.http_client.get(
            url,
            params=params,
            timeout=query.timeout_seconds,
        )

        if response.status_code != 200:
            raise FederatedQueryError(
                f"Loki query failed with status {response.status_code}"
            )

        data = response.json()
        if data.get("status") != "success":
            error = data.get("error", "Unknown error")
            raise FederatedQueryError(f"Loki query error: {error}")

        return data.get("data", {}).get("result", [])

    async def query_prometheus(
        self,
        query: str,
        clusters: list[str] | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        step: str = "60s",
        timeout: int = 30,
    ) -> FederatedResult:
        """Convenience method for Prometheus queries.

        Args:
            query: PromQL query string
            clusters: Specific clusters to query (None = all)
            start_time: Range query start time
            end_time: Range query end time
            step: Query resolution step
            timeout: Query timeout in seconds

        Returns:
            Federated query result
        """
        federated_query = FederatedQuery(
            query=query,
            query_type="prometheus",
            clusters=clusters or [],
            start_time=start_time,
            end_time=end_time,
            step=step,
            timeout_seconds=timeout,
        )
        return await self.execute(federated_query)

    async def query_loki(
        self,
        query: str,
        clusters: list[str] | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 1000,
        timeout: int = 60,
    ) -> FederatedResult:
        """Convenience method for Loki queries.

        Args:
            query: LogQL query string
            clusters: Specific clusters to query (None = all)
            start_time: Range query start time
            end_time: Range query end time
            limit: Maximum entries per cluster
            timeout: Query timeout in seconds

        Returns:
            Federated query result
        """
        federated_query = FederatedQuery(
            query=query,
            query_type="loki",
            clusters=clusters or [],
            start_time=start_time,
            end_time=end_time,
            limit=limit,
            timeout_seconds=timeout,
        )
        return await self.execute(federated_query)

    async def get_cluster_metrics_summary(
        self,
        clusters: list[str] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Get a summary of key metrics from each cluster.

        Args:
            clusters: Specific clusters (None = all available)

        Returns:
            Dictionary of cluster name to metrics summary
        """
        summaries: dict[str, dict[str, Any]] = {}

        # Define summary queries
        queries = {
            "node_count": 'count(kube_node_info)',
            "pod_count": 'count(kube_pod_info)',
            "running_pods": 'count(kube_pod_status_phase{phase="Running"})',
            "cpu_usage_percent": 'avg(100 - (avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100))',
            "memory_usage_percent": 'avg((1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100)',
        }

        target_clusters = self._get_target_clusters(
            FederatedQuery(query="", clusters=clusters or [])
        )

        for cluster in target_clusters:
            cluster_summary: dict[str, Any] = {
                "status": cluster.health.status.value,
                "metrics": {},
            }

            for metric_name, query in queries.items():
                try:
                    result = await self._query_cluster(
                        cluster,
                        FederatedQuery(query=query, query_type="prometheus"),
                    )
                    if result.success and result.data:
                        value = result.data[0].get("value", [None, None])
                        if isinstance(value, list) and len(value) > 1:
                            cluster_summary["metrics"][metric_name] = float(value[1])
                except Exception as e:
                    logger.warning(
                        "Failed to get metric",
                        cluster=cluster.name,
                        metric=metric_name,
                        error=str(e),
                    )

            summaries[cluster.name] = cluster_summary

        return summaries

    async def close(self) -> None:
        """Close the executor and release resources."""
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
            self._http_client = None


class FederatedMetricsAggregator:
    """Aggregator for combining metrics from multiple clusters.

    Provides methods for aggregating, merging, and transforming
    federated query results.
    """

    @staticmethod
    def merge_time_series(
        results: list[ClusterQueryResult],
        cluster_label: str = "__cluster__",
    ) -> list[dict[str, Any]]:
        """Merge time series data from multiple clusters.

        Args:
            results: Query results from multiple clusters
            cluster_label: Label to add for cluster identification

        Returns:
            Merged time series data
        """
        merged: list[dict[str, Any]] = []

        for result in results:
            if not result.success:
                continue

            for series in result.data:
                # Clone the series and add cluster label
                merged_series = series.copy()
                if "metric" in merged_series:
                    merged_series["metric"] = {
                        **merged_series.get("metric", {}),
                        cluster_label: result.cluster_name,
                    }
                merged.append(merged_series)

        return merged

    @staticmethod
    def aggregate_values(
        results: list[ClusterQueryResult],
        aggregation: str = "sum",
    ) -> float | None:
        """Aggregate scalar values from multiple clusters.

        Args:
            results: Query results from multiple clusters
            aggregation: Aggregation method (sum, avg, min, max)

        Returns:
            Aggregated value or None if no valid values
        """
        values: list[float] = []

        for result in results:
            if not result.success:
                continue

            for item in result.data:
                value = item.get("value", [None, None])
                if isinstance(value, list) and len(value) > 1:
                    try:
                        values.append(float(value[1]))
                    except (ValueError, TypeError):
                        pass

        if not values:
            return None

        if aggregation == "sum":
            return sum(values)
        elif aggregation == "avg":
            return sum(values) / len(values)
        elif aggregation == "min":
            return min(values)
        elif aggregation == "max":
            return max(values)
        else:
            return sum(values)

    @staticmethod
    def group_by_cluster(
        result: FederatedResult,
    ) -> dict[str, list[dict[str, Any]]]:
        """Group aggregated data by cluster.

        Args:
            result: Federated query result

        Returns:
            Data grouped by cluster name
        """
        grouped: dict[str, list[dict[str, Any]]] = {}

        for cluster_result in result.results:
            if cluster_result.success:
                grouped[cluster_result.cluster_name] = cluster_result.data

        return grouped

    @staticmethod
    def filter_by_labels(
        data: list[dict[str, Any]],
        labels: dict[str, str],
    ) -> list[dict[str, Any]]:
        """Filter data by label values.

        Args:
            data: Data items to filter
            labels: Label key-value pairs to match

        Returns:
            Filtered data
        """
        filtered: list[dict[str, Any]] = []

        for item in data:
            metric_labels = item.get("metric", {})
            if all(
                metric_labels.get(k) == v
                for k, v in labels.items()
            ):
                filtered.append(item)

        return filtered


# Singleton instance
_executor: FederatedQueryExecutor | None = None


def get_executor() -> FederatedQueryExecutor:
    """Get the global federated query executor.

    Returns:
        The global executor instance
    """
    global _executor
    if _executor is None:
        _executor = FederatedQueryExecutor()
    return _executor


async def federated_prometheus_query(
    query: str,
    clusters: list[str] | None = None,
    **kwargs: Any,
) -> FederatedResult:
    """Execute a federated Prometheus query.

    Convenience function for quick queries.

    Args:
        query: PromQL query string
        clusters: Specific clusters to query
        **kwargs: Additional query parameters

    Returns:
        Federated query result
    """
    executor = get_executor()
    return await executor.query_prometheus(query, clusters, **kwargs)


async def federated_loki_query(
    query: str,
    clusters: list[str] | None = None,
    **kwargs: Any,
) -> FederatedResult:
    """Execute a federated Loki query.

    Convenience function for quick queries.

    Args:
        query: LogQL query string
        clusters: Specific clusters to query
        **kwargs: Additional query parameters

    Returns:
        Federated query result
    """
    executor = get_executor()
    return await executor.query_loki(query, clusters, **kwargs)
