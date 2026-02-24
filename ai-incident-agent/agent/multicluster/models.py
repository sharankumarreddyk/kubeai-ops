"""Data models for multi-cluster support in the AI incident agent.

This module defines the data structures for managing multiple Kubernetes clusters,
federated queries, routing rules, and cross-cluster synchronization.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ClusterStatus(str, Enum):
    """Health status of a registered cluster."""

    ACTIVE = "active"  # Cluster is healthy and accepting requests
    DEGRADED = "degraded"  # Cluster is partially functional
    UNREACHABLE = "unreachable"  # Cluster cannot be reached
    MAINTENANCE = "maintenance"  # Cluster is in maintenance mode
    UNKNOWN = "unknown"  # Status has not been checked


class AuthMethod(str, Enum):
    """Authentication method for cluster access."""

    KUBECONFIG = "kubeconfig"  # Using kubeconfig file
    IN_CLUSTER = "in_cluster"  # Running inside the cluster
    SERVICE_ACCOUNT = "service_account"  # Using service account token
    TOKEN = "token"  # Using bearer token directly


class ClusterConfig(BaseModel):
    """Configuration for a Kubernetes cluster in the registry.

    Attributes:
        name: Unique identifier for the cluster
        environment: Deployment environment (production, staging, dev)
        region: Geographic region or availability zone
        prometheus_url: URL for the cluster's Prometheus instance
        loki_url: URL for the cluster's Loki instance
        kubeconfig_secret: K8s secret name containing kubeconfig
        kubeconfig_path: Path to kubeconfig file (alternative to secret)
        api_server: Kubernetes API server URL
        auth_method: How to authenticate to the cluster
        token_secret: Secret name containing bearer token
        labels: Arbitrary labels for filtering and organization
        priority: Priority for routing decisions (lower = higher priority)
        enabled: Whether the cluster is enabled for operations
    """

    name: str = Field(..., description="Unique cluster identifier")
    environment: str = Field(default="production", description="Deployment environment")
    region: str = Field(default="default", description="Geographic region")
    prometheus_url: str | None = Field(
        default=None, description="Prometheus endpoint URL"
    )
    loki_url: str | None = Field(default=None, description="Loki endpoint URL")
    alertmanager_url: str | None = Field(
        default=None, description="AlertManager endpoint URL"
    )
    kubeconfig_secret: str | None = Field(
        default=None, description="K8s secret containing kubeconfig"
    )
    kubeconfig_path: str | None = Field(
        default=None, description="Path to kubeconfig file"
    )
    api_server: str | None = Field(
        default=None, description="Kubernetes API server URL"
    )
    auth_method: AuthMethod = Field(
        default=AuthMethod.KUBECONFIG, description="Authentication method"
    )
    token_secret: str | None = Field(
        default=None, description="Secret containing bearer token"
    )
    labels: dict[str, str] = Field(
        default_factory=dict, description="Cluster labels for filtering"
    )
    priority: int = Field(
        default=100, description="Routing priority (lower = higher)"
    )
    enabled: bool = Field(default=True, description="Whether cluster is enabled")

    # Connection settings
    timeout_seconds: int = Field(
        default=30, description="Connection timeout in seconds"
    )
    retry_count: int = Field(default=3, description="Number of retries for failed requests")

    class Config:
        """Pydantic model configuration."""

        use_enum_values = True


class ClusterHealth(BaseModel):
    """Health and status information for a cluster.

    Attributes:
        status: Current cluster status
        last_check: When the health was last checked
        last_success: When the cluster was last successfully contacted
        consecutive_failures: Number of consecutive failed health checks
        latency_ms: Response latency in milliseconds
        prometheus_healthy: Whether Prometheus is reachable
        loki_healthy: Whether Loki is reachable
        kubernetes_healthy: Whether the Kubernetes API is reachable
        error_message: Last error message if unhealthy
        version: Kubernetes version if available
    """

    status: ClusterStatus = Field(
        default=ClusterStatus.UNKNOWN, description="Current status"
    )
    last_check: datetime | None = Field(
        default=None, description="Last health check time"
    )
    last_success: datetime | None = Field(
        default=None, description="Last successful check time"
    )
    consecutive_failures: int = Field(
        default=0, description="Consecutive failed checks"
    )
    latency_ms: float | None = Field(
        default=None, description="Response latency in ms"
    )
    prometheus_healthy: bool = Field(default=False, description="Prometheus status")
    loki_healthy: bool = Field(default=False, description="Loki status")
    kubernetes_healthy: bool = Field(default=False, description="Kubernetes API status")
    error_message: str | None = Field(default=None, description="Last error message")
    version: str | None = Field(default=None, description="Kubernetes version")

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat() if v else None}


class RegisteredCluster(BaseModel):
    """A cluster registered in the cluster registry.

    Combines configuration with runtime health status.

    Attributes:
        config: Cluster configuration
        health: Current health status
        registered_at: When the cluster was registered
        updated_at: When the cluster info was last updated
    """

    config: ClusterConfig
    health: ClusterHealth = Field(default_factory=ClusterHealth)
    registered_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @property
    def name(self) -> str:
        """Get cluster name."""
        return self.config.name

    @property
    def is_active(self) -> bool:
        """Check if cluster is active and healthy."""
        return (
            self.config.enabled
            and self.health.status == ClusterStatus.ACTIVE
        )

    @property
    def is_available(self) -> bool:
        """Check if cluster is available for queries (active or degraded)."""
        return (
            self.config.enabled
            and self.health.status in (ClusterStatus.ACTIVE, ClusterStatus.DEGRADED)
        )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class FederatedQuery(BaseModel):
    """Request for a federated query across multiple clusters.

    Attributes:
        query: The query string (PromQL for Prometheus, LogQL for Loki)
        query_type: Type of query (prometheus or loki)
        clusters: Specific clusters to query (empty = all active)
        start_time: Query start time
        end_time: Query end time
        step: Query step/resolution for range queries
        limit: Maximum results per cluster
        timeout_seconds: Query timeout
        fail_fast: Stop on first error vs collect partial results
        labels: Additional labels to filter clusters
    """

    query: str = Field(..., description="Query string (PromQL/LogQL)")
    query_type: str = Field(default="prometheus", description="Query type")
    clusters: list[str] = Field(
        default_factory=list, description="Specific clusters to query"
    )
    start_time: datetime | None = Field(default=None, description="Query start time")
    end_time: datetime | None = Field(default=None, description="Query end time")
    step: str = Field(default="60s", description="Query resolution step")
    limit: int = Field(default=1000, description="Max results per cluster")
    timeout_seconds: int = Field(default=30, description="Query timeout")
    fail_fast: bool = Field(
        default=False, description="Stop on first error"
    )
    labels: dict[str, str] = Field(
        default_factory=dict, description="Labels to filter clusters"
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat() if v else None}


class ClusterQueryResult(BaseModel):
    """Result from querying a single cluster.

    Attributes:
        cluster_name: Name of the cluster
        success: Whether the query succeeded
        data: Query result data
        error: Error message if failed
        latency_ms: Query latency in milliseconds
        timestamp: When the query was executed
    """

    cluster_name: str = Field(..., description="Cluster name")
    success: bool = Field(default=True, description="Query success status")
    data: list[dict[str, Any]] = Field(
        default_factory=list, description="Query results"
    )
    error: str | None = Field(default=None, description="Error message")
    latency_ms: float | None = Field(default=None, description="Query latency")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class FederatedResult(BaseModel):
    """Aggregated result from a federated query across clusters.

    Attributes:
        query: Original query request
        results: Results from each cluster
        total_clusters: Total clusters queried
        successful_clusters: Number of successful queries
        failed_clusters: Number of failed queries
        aggregated_data: Combined and labeled data from all clusters
        execution_time_ms: Total execution time
        timestamp: When the query was executed
    """

    query: FederatedQuery
    results: list[ClusterQueryResult] = Field(
        default_factory=list, description="Per-cluster results"
    )
    total_clusters: int = Field(default=0, description="Total clusters queried")
    successful_clusters: int = Field(default=0, description="Successful queries")
    failed_clusters: int = Field(default=0, description="Failed queries")
    aggregated_data: list[dict[str, Any]] = Field(
        default_factory=list, description="Aggregated data with cluster labels"
    )
    execution_time_ms: float = Field(default=0.0, description="Total execution time")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @property
    def partial_success(self) -> bool:
        """Check if query had partial success (some clusters failed)."""
        return self.successful_clusters > 0 and self.failed_clusters > 0

    @property
    def success(self) -> bool:
        """Check if all queries succeeded."""
        return self.failed_clusters == 0 and self.successful_clusters > 0

    def get_errors(self) -> list[tuple[str, str]]:
        """Get list of (cluster_name, error) tuples for failed queries."""
        return [
            (r.cluster_name, r.error or "Unknown error")
            for r in self.results
            if not r.success
        ]

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class RoutingMatchCondition(BaseModel):
    """Condition for matching alerts to routing rules.

    Attributes:
        namespace: Namespace pattern to match (supports wildcards)
        service: Service pattern to match
        alertname: Alert name pattern to match
        labels: Label key-value patterns to match
        severity: Severity level to match
        region: Region pattern to match
    """

    namespace: str | None = Field(default=None, description="Namespace pattern")
    service: str | None = Field(default=None, description="Service pattern")
    alertname: str | None = Field(default=None, description="Alert name pattern")
    labels: dict[str, str] = Field(
        default_factory=dict, description="Label patterns"
    )
    severity: str | None = Field(default=None, description="Severity level")
    region: str | None = Field(default=None, description="Region pattern")


class RoutingRule(BaseModel):
    """Rule for routing incidents to specific clusters.

    Attributes:
        name: Rule name for identification
        match: Conditions that must match
        target: Target cluster name
        fallback: Fallback cluster if target is unavailable
        priority: Rule priority (lower = higher priority)
        enabled: Whether the rule is active
        description: Human-readable description
    """

    name: str = Field(..., description="Rule identifier")
    match: RoutingMatchCondition = Field(
        default_factory=RoutingMatchCondition, description="Match conditions"
    )
    target: str = Field(..., description="Target cluster name")
    fallback: str | None = Field(
        default=None, description="Fallback cluster"
    )
    priority: int = Field(default=100, description="Rule priority")
    enabled: bool = Field(default=True, description="Rule is active")
    description: str = Field(default="", description="Rule description")


class RoutingDecision(BaseModel):
    """Result of routing decision for an incident.

    Attributes:
        incident_id: The incident being routed
        primary_cluster: Primary target cluster
        additional_clusters: Additional clusters for multi-cluster incidents
        matched_rule: Rule that matched (if any)
        is_multi_cluster: Whether incident spans multiple clusters
        confidence: Confidence in the routing decision
        reason: Explanation for the routing decision
    """

    incident_id: str = Field(..., description="Incident ID")
    primary_cluster: str = Field(..., description="Primary target cluster")
    additional_clusters: list[str] = Field(
        default_factory=list, description="Additional clusters"
    )
    matched_rule: str | None = Field(
        default=None, description="Matched rule name"
    )
    is_multi_cluster: bool = Field(
        default=False, description="Multi-cluster incident"
    )
    confidence: float = Field(default=1.0, description="Routing confidence")
    reason: str = Field(default="", description="Routing explanation")


class SyncEvent(BaseModel):
    """Event for cross-cluster synchronization.

    Attributes:
        event_id: Unique event identifier
        event_type: Type of sync event
        source_cluster: Cluster that originated the event
        incident_id: Related incident ID
        payload: Event payload data
        timestamp: When the event occurred
        processed: Whether the event has been processed
    """

    event_id: str = Field(..., description="Event identifier")
    event_type: str = Field(..., description="Event type")
    source_cluster: str = Field(..., description="Source cluster")
    incident_id: str = Field(..., description="Related incident")
    payload: dict[str, Any] = Field(
        default_factory=dict, description="Event payload"
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    processed: bool = Field(default=False, description="Processing status")

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class SyncState(BaseModel):
    """Synchronization state for an incident across clusters.

    Attributes:
        incident_id: The incident being synced
        source_cluster: Cluster where incident originated
        synced_clusters: Clusters that have received the sync
        last_sync: Last sync timestamp
        version: Sync version for conflict resolution
        status: Current sync status
    """

    incident_id: str = Field(..., description="Incident ID")
    source_cluster: str = Field(..., description="Source cluster")
    synced_clusters: list[str] = Field(
        default_factory=list, description="Synced clusters"
    )
    last_sync: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    version: int = Field(default=1, description="Sync version")
    status: str = Field(default="synced", description="Sync status")

    class Config:
        """Pydantic model configuration."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class ConflictResolutionStrategy(str, Enum):
    """Strategy for resolving cross-cluster sync conflicts."""

    LAST_WRITE_WINS = "last_write_wins"  # Most recent update wins
    SOURCE_PRIORITY = "source_priority"  # Source cluster always wins
    MERGE = "merge"  # Attempt to merge changes
    MANUAL = "manual"  # Require manual resolution


class MultiClusterConfig(BaseModel):
    """Configuration for multi-cluster support.

    Attributes:
        enabled: Whether multi-cluster support is enabled
        clusters: List of cluster configurations
        routing: Routing configuration
        sync: Synchronization configuration
    """

    enabled: bool = Field(default=False, description="Enable multi-cluster")
    clusters: list[ClusterConfig] = Field(
        default_factory=list, description="Cluster configurations"
    )
    default_cluster: str | None = Field(
        default=None, description="Default cluster name"
    )
    routing_rules: list[RoutingRule] = Field(
        default_factory=list, description="Routing rules"
    )
    sync_enabled: bool = Field(
        default=True, description="Enable cross-cluster sync"
    )
    conflict_resolution: ConflictResolutionStrategy = Field(
        default=ConflictResolutionStrategy.LAST_WRITE_WINS,
        description="Conflict resolution strategy",
    )
    health_check_interval_seconds: int = Field(
        default=30, description="Health check interval"
    )
    federated_query_timeout_seconds: int = Field(
        default=60, description="Federated query timeout"
    )
    federated_query_parallel: bool = Field(
        default=True, description="Execute federated queries in parallel"
    )
