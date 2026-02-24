"""Multi-cluster support for the KubeAI-Ops AI incident agent.

This module provides functionality for managing incidents across multiple
Kubernetes clusters, including:

- Cluster Registry: Register and manage multiple clusters with health monitoring
- Federated Queries: Execute queries across multiple Prometheus/Loki instances
- Incident Routing: Route incidents to the correct cluster(s)
- Cross-Cluster Sync: Synchronize incident state and correlate related incidents

Example configuration:

    multicluster:
      enabled: true
      clusters:
        - name: production-us-east
          environment: production
          region: us-east-1
          prometheus_url: https://prometheus.us-east.example.com
          loki_url: https://loki.us-east.example.com
          kubeconfig_secret: prod-us-east-kubeconfig
          labels:
            tier: primary
        - name: production-eu-west
          environment: production
          region: eu-west-1
          prometheus_url: https://prometheus.eu-west.example.com
          loki_url: https://loki.eu-west.example.com
          kubeconfig_secret: prod-eu-west-kubeconfig
          labels:
            tier: secondary
      routing:
        default_cluster: production-us-east
        rules:
          - match:
              namespace: eu-*
            target: production-eu-west
"""

from typing import Any

from .models import (
    # Enums
    AuthMethod,
    ClusterStatus,
    ConflictResolutionStrategy,
    # Cluster models
    ClusterConfig,
    ClusterHealth,
    RegisteredCluster,
    # Query models
    ClusterQueryResult,
    FederatedQuery,
    FederatedResult,
    # Routing models
    RoutingDecision,
    RoutingMatchCondition,
    RoutingRule,
    # Sync models
    SyncEvent,
    SyncState,
    # Config model
    MultiClusterConfig,
)

from .registry import (
    ClusterRegistry,
    ClusterRegistryError,
    ClusterNotFoundError,
    ClusterAlreadyExistsError,
    get_registry,
    initialize_registry,
)

from .federation import (
    FederatedQueryExecutor,
    FederatedQueryError,
    NoAvailableClustersError,
    FederatedMetricsAggregator,
    get_executor,
    federated_prometheus_query,
    federated_loki_query,
)

from .routing import (
    IncidentRouter,
    RoutingError,
    NoTargetClusterError,
    get_router,
    configure_router,
)

from .sync import (
    IncidentSyncManager,
    IncidentCorrelator,
    SyncError,
    ConflictError,
    LeaderElectionError,
    get_sync_manager,
    get_correlator,
    configure_sync,
)


__all__ = [
    # Models - Enums
    "AuthMethod",
    "ClusterStatus",
    "ConflictResolutionStrategy",
    # Models - Cluster
    "ClusterConfig",
    "ClusterHealth",
    "RegisteredCluster",
    # Models - Query
    "ClusterQueryResult",
    "FederatedQuery",
    "FederatedResult",
    # Models - Routing
    "RoutingDecision",
    "RoutingMatchCondition",
    "RoutingRule",
    # Models - Sync
    "SyncEvent",
    "SyncState",
    # Models - Config
    "MultiClusterConfig",
    # Registry
    "ClusterRegistry",
    "ClusterRegistryError",
    "ClusterNotFoundError",
    "ClusterAlreadyExistsError",
    "get_registry",
    "initialize_registry",
    # Federation
    "FederatedQueryExecutor",
    "FederatedQueryError",
    "NoAvailableClustersError",
    "FederatedMetricsAggregator",
    "get_executor",
    "federated_prometheus_query",
    "federated_loki_query",
    # Routing
    "IncidentRouter",
    "RoutingError",
    "NoTargetClusterError",
    "get_router",
    "configure_router",
    # Sync
    "IncidentSyncManager",
    "IncidentCorrelator",
    "SyncError",
    "ConflictError",
    "LeaderElectionError",
    "get_sync_manager",
    "get_correlator",
    "configure_sync",
]


async def setup_multicluster(config: MultiClusterConfig) -> dict[str, Any]:
    """Initialize multi-cluster support from configuration.

    This is the main entry point for setting up multi-cluster support.
    It initializes the registry, router, and sync manager based on the
    provided configuration.

    Args:
        config: Multi-cluster configuration

    Returns:
        Dictionary with initialized components:
            - registry: ClusterRegistry instance
            - router: IncidentRouter instance
            - sync_manager: IncidentSyncManager instance (if sync enabled)
            - executor: FederatedQueryExecutor instance

    Example:
        config = MultiClusterConfig(
            enabled=True,
            clusters=[
                ClusterConfig(
                    name="prod-us-east",
                    environment="production",
                    prometheus_url="http://prometheus.us-east:9090",
                ),
            ],
            default_cluster="prod-us-east",
        )
        components = await setup_multicluster(config)
        registry = components["registry"]
    """
    if not config.enabled:
        raise ValueError("Multi-cluster support is not enabled in configuration")

    # Initialize registry with clusters
    registry = await initialize_registry(
        clusters=config.clusters,
        health_check_interval=config.health_check_interval_seconds,
        check_health=True,
    )

    # Configure router
    router = configure_router(
        rules=config.routing_rules,
        default_cluster=config.default_cluster,
    )

    # Initialize executor
    executor = FederatedQueryExecutor(
        registry=registry,
        default_timeout=config.federated_query_timeout_seconds,
    )

    result = {
        "registry": registry,
        "router": router,
        "executor": executor,
    }

    # Configure sync if enabled
    if config.sync_enabled:
        sync_manager = configure_sync(
            local_cluster=config.default_cluster or (
                config.clusters[0].name if config.clusters else "local"
            ),
            conflict_strategy=config.conflict_resolution,
        )
        result["sync_manager"] = sync_manager

    return result


async def teardown_multicluster() -> None:
    """Tear down multi-cluster support and release resources.

    This should be called during application shutdown to properly
    clean up background tasks and connections.
    """
    # Stop registry health monitoring
    registry = get_registry()
    await registry.close()

    # Stop sync loop
    try:
        sync_manager = get_sync_manager()
        await sync_manager.stop_sync_loop()
    except Exception:
        pass

    # Close executor
    try:
        executor = get_executor()
        await executor.close()
    except Exception:
        pass
