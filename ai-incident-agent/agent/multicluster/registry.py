"""Cluster registry for managing multiple Kubernetes clusters.

This module provides functionality for registering, unregistering, and managing
multiple Kubernetes clusters, including health checking and status tracking.
"""

import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from .models import (
    AuthMethod,
    ClusterConfig,
    ClusterHealth,
    ClusterStatus,
    RegisteredCluster,
)

try:
    from ..utils.logging import get_logger
except ImportError:
    import logging
    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)

logger = get_logger(__name__)


class ClusterRegistryError(Exception):
    """Base exception for cluster registry errors."""

    pass


class ClusterNotFoundError(ClusterRegistryError):
    """Raised when a cluster is not found in the registry."""

    pass


class ClusterAlreadyExistsError(ClusterRegistryError):
    """Raised when attempting to register a cluster that already exists."""

    pass


class ClusterRegistry:
    """Registry for managing multiple Kubernetes clusters.

    The registry maintains a collection of clusters with their configurations
    and health status, providing methods for registration, health checking,
    and cluster selection.

    Attributes:
        clusters: Dictionary of registered clusters by name
        health_check_interval: Interval between health checks in seconds
    """

    def __init__(
        self,
        health_check_interval: int = 30,
        http_timeout: float = 10.0,
    ) -> None:
        """Initialize the cluster registry.

        Args:
            health_check_interval: Interval between health checks in seconds
            http_timeout: HTTP request timeout for health checks
        """
        self._clusters: dict[str, RegisteredCluster] = {}
        self._health_check_interval = health_check_interval
        self._http_timeout = http_timeout
        self._http_client: httpx.AsyncClient | None = None
        self._health_check_task: asyncio.Task[None] | None = None
        self._shutdown_event = asyncio.Event()
        self._listeners: list[Callable[[str, ClusterStatus], None]] = []

    @property
    def clusters(self) -> dict[str, RegisteredCluster]:
        """Get all registered clusters."""
        return self._clusters.copy()

    @property
    def http_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client for health checks."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._http_timeout),
                follow_redirects=True,
            )
        return self._http_client

    async def register(
        self,
        config: ClusterConfig,
        check_health: bool = True,
    ) -> RegisteredCluster:
        """Register a new cluster in the registry.

        Args:
            config: Cluster configuration
            check_health: Whether to perform initial health check

        Returns:
            The registered cluster

        Raises:
            ClusterAlreadyExistsError: If cluster with same name exists
        """
        if config.name in self._clusters:
            raise ClusterAlreadyExistsError(
                f"Cluster '{config.name}' is already registered"
            )

        cluster = RegisteredCluster(config=config)

        if check_health:
            health = await self._check_cluster_health(cluster)
            cluster.health = health

        self._clusters[config.name] = cluster

        logger.info(
            "Cluster registered",
            cluster_name=config.name,
            environment=config.environment,
            region=config.region,
            status=cluster.health.status.value,
        )

        return cluster

    async def unregister(self, name: str) -> RegisteredCluster:
        """Unregister a cluster from the registry.

        Args:
            name: Name of the cluster to unregister

        Returns:
            The unregistered cluster

        Raises:
            ClusterNotFoundError: If cluster is not found
        """
        if name not in self._clusters:
            raise ClusterNotFoundError(f"Cluster '{name}' not found")

        cluster = self._clusters.pop(name)

        logger.info(
            "Cluster unregistered",
            cluster_name=name,
        )

        return cluster

    def get(self, name: str) -> RegisteredCluster:
        """Get a cluster by name.

        Args:
            name: Cluster name

        Returns:
            The registered cluster

        Raises:
            ClusterNotFoundError: If cluster is not found
        """
        if name not in self._clusters:
            raise ClusterNotFoundError(f"Cluster '{name}' not found")
        return self._clusters[name]

    def get_or_none(self, name: str) -> RegisteredCluster | None:
        """Get a cluster by name or return None.

        Args:
            name: Cluster name

        Returns:
            The registered cluster or None
        """
        return self._clusters.get(name)

    def list_clusters(
        self,
        status: ClusterStatus | None = None,
        environment: str | None = None,
        region: str | None = None,
        labels: dict[str, str] | None = None,
        enabled_only: bool = True,
    ) -> list[RegisteredCluster]:
        """List clusters matching the given filters.

        Args:
            status: Filter by status
            environment: Filter by environment
            region: Filter by region
            labels: Filter by labels (all must match)
            enabled_only: Only return enabled clusters

        Returns:
            List of matching clusters
        """
        clusters = list(self._clusters.values())

        if enabled_only:
            clusters = [c for c in clusters if c.config.enabled]

        if status is not None:
            clusters = [c for c in clusters if c.health.status == status]

        if environment is not None:
            clusters = [c for c in clusters if c.config.environment == environment]

        if region is not None:
            clusters = [c for c in clusters if c.config.region == region]

        if labels:
            clusters = [
                c for c in clusters
                if all(
                    c.config.labels.get(k) == v
                    for k, v in labels.items()
                )
            ]

        return clusters

    def get_active_clusters(self) -> list[RegisteredCluster]:
        """Get all active and healthy clusters.

        Returns:
            List of active clusters
        """
        return self.list_clusters(status=ClusterStatus.ACTIVE)

    def get_available_clusters(self) -> list[RegisteredCluster]:
        """Get all available clusters (active or degraded).

        Returns:
            List of available clusters
        """
        return [
            c for c in self.list_clusters()
            if c.health.status in (ClusterStatus.ACTIVE, ClusterStatus.DEGRADED)
        ]

    async def update_config(
        self,
        name: str,
        config: ClusterConfig,
    ) -> RegisteredCluster:
        """Update a cluster's configuration.

        Args:
            name: Cluster name
            config: New configuration

        Returns:
            Updated cluster

        Raises:
            ClusterNotFoundError: If cluster is not found
        """
        if name not in self._clusters:
            raise ClusterNotFoundError(f"Cluster '{name}' not found")

        cluster = self._clusters[name]
        cluster.config = config
        cluster.updated_at = datetime.now(timezone.utc)

        logger.info(
            "Cluster configuration updated",
            cluster_name=name,
        )

        return cluster

    async def _check_cluster_health(
        self,
        cluster: RegisteredCluster,
    ) -> ClusterHealth:
        """Check the health of a cluster.

        Args:
            cluster: Cluster to check

        Returns:
            Updated health status
        """
        health = ClusterHealth(last_check=datetime.now(timezone.utc))
        start_time = time.monotonic()

        try:
            # Check Prometheus if configured
            if cluster.config.prometheus_url:
                health.prometheus_healthy = await self._check_prometheus(
                    cluster.config.prometheus_url
                )

            # Check Loki if configured
            if cluster.config.loki_url:
                health.loki_healthy = await self._check_loki(
                    cluster.config.loki_url
                )

            # Check Kubernetes API if configured
            if cluster.config.api_server:
                health.kubernetes_healthy = await self._check_kubernetes_api(
                    cluster.config
                )

            # Calculate overall status
            health.latency_ms = (time.monotonic() - start_time) * 1000

            if health.prometheus_healthy or health.kubernetes_healthy:
                if health.prometheus_healthy and health.loki_healthy:
                    health.status = ClusterStatus.ACTIVE
                else:
                    health.status = ClusterStatus.DEGRADED
                health.last_success = datetime.now(timezone.utc)
                health.consecutive_failures = 0
            else:
                health.status = ClusterStatus.UNREACHABLE
                health.consecutive_failures = (
                    cluster.health.consecutive_failures + 1
                )

        except Exception as e:
            health.status = ClusterStatus.UNREACHABLE
            health.error_message = str(e)
            health.consecutive_failures = cluster.health.consecutive_failures + 1

            logger.warning(
                "Cluster health check failed",
                cluster_name=cluster.name,
                error=str(e),
            )

        # Notify listeners if status changed
        if health.status != cluster.health.status:
            await self._notify_status_change(cluster.name, health.status)

        return health

    async def _check_prometheus(self, url: str) -> bool:
        """Check if Prometheus is healthy.

        Args:
            url: Prometheus base URL

        Returns:
            True if healthy
        """
        try:
            response = await self.http_client.get(
                f"{url.rstrip('/')}/api/v1/status/buildinfo"
            )
            return response.status_code == 200
        except Exception:
            return False

    async def _check_loki(self, url: str) -> bool:
        """Check if Loki is healthy.

        Args:
            url: Loki base URL

        Returns:
            True if healthy
        """
        try:
            response = await self.http_client.get(
                f"{url.rstrip('/')}/ready"
            )
            return response.status_code == 200
        except Exception:
            return False

    async def _check_kubernetes_api(self, config: ClusterConfig) -> bool:
        """Check if Kubernetes API is healthy.

        Args:
            config: Cluster configuration

        Returns:
            True if healthy
        """
        try:
            # For now, just check if the API server responds
            # In production, this would use the kubernetes client
            response = await self.http_client.get(
                f"{config.api_server}/healthz",
                headers=await self._get_auth_headers(config),
            )
            return response.status_code == 200
        except Exception:
            return False

    async def _get_auth_headers(self, config: ClusterConfig) -> dict[str, str]:
        """Get authentication headers for a cluster.

        Args:
            config: Cluster configuration

        Returns:
            Headers dictionary
        """
        headers: dict[str, str] = {}

        if config.auth_method == AuthMethod.TOKEN and config.token_secret:
            # In production, this would retrieve the token from K8s secret
            # For now, return empty headers
            pass

        return headers

    async def check_health(self, name: str) -> ClusterHealth:
        """Perform a health check on a specific cluster.

        Args:
            name: Cluster name

        Returns:
            Updated health status

        Raises:
            ClusterNotFoundError: If cluster is not found
        """
        if name not in self._clusters:
            raise ClusterNotFoundError(f"Cluster '{name}' not found")

        cluster = self._clusters[name]
        health = await self._check_cluster_health(cluster)
        cluster.health = health
        cluster.updated_at = datetime.now(timezone.utc)

        return health

    async def check_all_health(self) -> dict[str, ClusterHealth]:
        """Perform health checks on all registered clusters.

        Returns:
            Dictionary of cluster name to health status
        """
        results: dict[str, ClusterHealth] = {}

        # Check all clusters in parallel
        tasks = [
            self._check_cluster_health(cluster)
            for cluster in self._clusters.values()
        ]

        health_results = await asyncio.gather(*tasks, return_exceptions=True)

        for cluster, health in zip(self._clusters.values(), health_results):
            if isinstance(health, Exception):
                health = ClusterHealth(
                    status=ClusterStatus.UNREACHABLE,
                    error_message=str(health),
                    last_check=datetime.now(timezone.utc),
                    consecutive_failures=cluster.health.consecutive_failures + 1,
                )

            cluster.health = health
            cluster.updated_at = datetime.now(timezone.utc)
            results[cluster.name] = health

        return results

    def add_status_listener(
        self,
        listener: Callable[[str, ClusterStatus], None],
    ) -> None:
        """Add a listener for cluster status changes.

        Args:
            listener: Callback function(cluster_name, new_status)
        """
        self._listeners.append(listener)

    def remove_status_listener(
        self,
        listener: Callable[[str, ClusterStatus], None],
    ) -> None:
        """Remove a status change listener.

        Args:
            listener: Listener to remove
        """
        if listener in self._listeners:
            self._listeners.remove(listener)

    async def _notify_status_change(
        self,
        cluster_name: str,
        new_status: ClusterStatus,
    ) -> None:
        """Notify listeners of a status change.

        Args:
            cluster_name: Name of the cluster
            new_status: New status
        """
        logger.info(
            "Cluster status changed",
            cluster_name=cluster_name,
            new_status=new_status.value,
        )

        for listener in self._listeners:
            try:
                listener(cluster_name, new_status)
            except Exception as e:
                logger.error(
                    "Error notifying status listener",
                    error=str(e),
                )

    async def start_health_monitoring(self) -> None:
        """Start background health monitoring for all clusters."""
        if self._health_check_task is not None:
            return

        self._shutdown_event.clear()
        self._health_check_task = asyncio.create_task(
            self._health_check_loop()
        )

        logger.info(
            "Started cluster health monitoring",
            interval=self._health_check_interval,
        )

    async def stop_health_monitoring(self) -> None:
        """Stop background health monitoring."""
        self._shutdown_event.set()

        if self._health_check_task is not None:
            self._health_check_task.cancel()
            try:
                await self._health_check_task
            except asyncio.CancelledError:
                pass
            self._health_check_task = None

        logger.info("Stopped cluster health monitoring")

    async def _health_check_loop(self) -> None:
        """Background loop for periodic health checks."""
        while not self._shutdown_event.is_set():
            try:
                await self.check_all_health()
            except Exception as e:
                logger.error(
                    "Error in health check loop",
                    error=str(e),
                )

            try:
                await asyncio.wait_for(
                    self._shutdown_event.wait(),
                    timeout=self._health_check_interval,
                )
            except asyncio.TimeoutError:
                pass

    async def close(self) -> None:
        """Close the registry and release resources."""
        await self.stop_health_monitoring()

        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
            self._http_client = None

        logger.info("Cluster registry closed")

    def to_dict(self) -> dict[str, Any]:
        """Export registry state as dictionary.

        Returns:
            Registry state
        """
        return {
            "clusters": {
                name: {
                    "config": cluster.config.model_dump(),
                    "health": cluster.health.model_dump(),
                    "registered_at": cluster.registered_at.isoformat(),
                    "updated_at": cluster.updated_at.isoformat(),
                }
                for name, cluster in self._clusters.items()
            },
            "health_check_interval": self._health_check_interval,
        }

    @classmethod
    async def from_config(
        cls,
        clusters: list[ClusterConfig],
        health_check_interval: int = 30,
        check_health: bool = True,
    ) -> "ClusterRegistry":
        """Create a registry from a list of cluster configurations.

        Args:
            clusters: List of cluster configurations
            health_check_interval: Health check interval in seconds
            check_health: Whether to perform initial health checks

        Returns:
            Initialized cluster registry
        """
        registry = cls(health_check_interval=health_check_interval)

        for config in clusters:
            await registry.register(config, check_health=check_health)

        return registry


# Singleton instance for global access
_registry: ClusterRegistry | None = None


def get_registry() -> ClusterRegistry:
    """Get the global cluster registry instance.

    Returns:
        The global cluster registry

    Raises:
        RuntimeError: If registry has not been initialized
    """
    global _registry
    if _registry is None:
        _registry = ClusterRegistry()
    return _registry


async def initialize_registry(
    clusters: list[ClusterConfig],
    health_check_interval: int = 30,
    check_health: bool = True,
) -> ClusterRegistry:
    """Initialize the global cluster registry.

    Args:
        clusters: List of cluster configurations
        health_check_interval: Health check interval in seconds
        check_health: Whether to perform initial health checks

    Returns:
        The initialized global registry
    """
    global _registry
    _registry = await ClusterRegistry.from_config(
        clusters,
        health_check_interval=health_check_interval,
        check_health=check_health,
    )
    return _registry
