"""Cross-cluster incident synchronization.

This module provides functionality for synchronizing incident state across
multiple clusters, including event propagation and conflict resolution.
"""

import asyncio
import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from .models import (
    ConflictResolutionStrategy,
    RegisteredCluster,
    SyncEvent,
    SyncState,
)
from .registry import ClusterRegistry, get_registry

try:
    from ..utils.logging import get_logger
except ImportError:
    import logging
    def get_logger(name: str) -> logging.Logger:
        return logging.getLogger(name)

logger = get_logger(__name__)


class SyncError(Exception):
    """Base exception for sync errors."""

    pass


class ConflictError(SyncError):
    """Raised when a sync conflict cannot be resolved."""

    pass


class LeaderElectionError(SyncError):
    """Raised when leader election fails."""

    pass


class IncidentSyncManager:
    """Manager for cross-cluster incident synchronization.

    Handles syncing incident state across clusters, event propagation,
    correlation of related incidents, and conflict resolution.

    Attributes:
        registry: Cluster registry for cluster information
        local_cluster: Name of the local cluster
        conflict_strategy: Strategy for resolving conflicts
    """

    def __init__(
        self,
        registry: ClusterRegistry | None = None,
        local_cluster: str | None = None,
        conflict_strategy: ConflictResolutionStrategy = ConflictResolutionStrategy.LAST_WRITE_WINS,
    ) -> None:
        """Initialize the sync manager.

        Args:
            registry: Cluster registry (uses global if not provided)
            local_cluster: Name of this cluster
            conflict_strategy: Strategy for resolving sync conflicts
        """
        self._registry = registry
        self._local_cluster = local_cluster
        self._conflict_strategy = conflict_strategy

        # Sync state tracking
        self._sync_states: dict[str, SyncState] = {}
        self._pending_events: list[SyncEvent] = []
        self._event_handlers: dict[str, list[Callable[[SyncEvent], None]]] = {}

        # Leader election
        self._is_leader = False
        self._leader_cluster: str | None = None
        self._leader_lease_expiry: datetime | None = None

        # Background tasks
        self._sync_task: asyncio.Task[None] | None = None
        self._leader_task: asyncio.Task[None] | None = None
        self._shutdown_event = asyncio.Event()

        # Configuration
        self._sync_interval = 30  # seconds
        self._leader_lease_duration = 60  # seconds
        self._event_retention_hours = 24

    @property
    def registry(self) -> ClusterRegistry:
        """Get the cluster registry."""
        if self._registry is None:
            self._registry = get_registry()
        return self._registry

    @property
    def local_cluster(self) -> str:
        """Get local cluster name."""
        if self._local_cluster is None:
            raise SyncError("Local cluster name not configured")
        return self._local_cluster

    @property
    def is_leader(self) -> bool:
        """Check if this instance is the sync leader."""
        if self._leader_lease_expiry is None:
            return False
        return (
            self._is_leader
            and datetime.now(timezone.utc) < self._leader_lease_expiry
        )

    def set_local_cluster(self, name: str) -> None:
        """Set the local cluster name.

        Args:
            name: Local cluster name
        """
        self._local_cluster = name

    async def sync_incident(
        self,
        incident_id: str,
        incident_data: dict[str, Any],
        target_clusters: list[str] | None = None,
    ) -> SyncState:
        """Sync an incident to other clusters.

        Args:
            incident_id: Incident identifier
            incident_data: Incident data to sync
            target_clusters: Specific clusters (None = all available)

        Returns:
            Updated sync state
        """
        if target_clusters is None:
            available = self.registry.get_available_clusters()
            target_clusters = [
                c.name for c in available
                if c.name != self._local_cluster
            ]

        logger.info(
            "Syncing incident",
            incident_id=incident_id,
            targets=target_clusters,
        )

        # Get or create sync state
        if incident_id in self._sync_states:
            sync_state = self._sync_states[incident_id]
            sync_state.version += 1
        else:
            sync_state = SyncState(
                incident_id=incident_id,
                source_cluster=self.local_cluster,
            )
            self._sync_states[incident_id] = sync_state

        # Create sync event
        event = SyncEvent(
            event_id=str(uuid.uuid4()),
            event_type="incident_sync",
            source_cluster=self.local_cluster,
            incident_id=incident_id,
            payload={
                "incident_data": incident_data,
                "version": sync_state.version,
            },
        )

        # Propagate to target clusters
        synced_clusters: list[str] = []
        for cluster_name in target_clusters:
            try:
                await self._send_event(cluster_name, event)
                synced_clusters.append(cluster_name)
            except Exception as e:
                logger.warning(
                    "Failed to sync to cluster",
                    cluster=cluster_name,
                    error=str(e),
                )

        # Update sync state
        sync_state.synced_clusters = synced_clusters
        sync_state.last_sync = datetime.now(timezone.utc)
        sync_state.status = "synced" if synced_clusters else "failed"

        return sync_state

    async def _send_event(
        self,
        cluster_name: str,
        event: SyncEvent,
    ) -> None:
        """Send a sync event to a cluster.

        In production, this would use a message queue or HTTP API.
        For now, this is a placeholder that stores events locally.

        Args:
            cluster_name: Target cluster name
            event: Event to send
        """
        # In a real implementation, this would:
        # 1. Get the cluster's sync endpoint
        # 2. POST the event to the endpoint
        # 3. Handle retries and failures

        # For now, store in pending events for testing
        self._pending_events.append(event)

        logger.debug(
            "Event sent to cluster",
            cluster=cluster_name,
            event_id=event.event_id,
        )

    async def receive_event(self, event: SyncEvent) -> None:
        """Process a received sync event.

        Args:
            event: Received event
        """
        logger.debug(
            "Received sync event",
            event_id=event.event_id,
            event_type=event.event_type,
            source=event.source_cluster,
        )

        # Check for conflicts
        if event.incident_id in self._sync_states:
            existing = self._sync_states[event.incident_id]
            incoming_version = event.payload.get("version", 0)

            if incoming_version <= existing.version:
                # Potential conflict
                await self._resolve_conflict(existing, event)
                return

        # Update local state
        sync_state = SyncState(
            incident_id=event.incident_id,
            source_cluster=event.source_cluster,
            version=event.payload.get("version", 1),
            last_sync=event.timestamp,
        )
        self._sync_states[event.incident_id] = sync_state

        # Notify handlers
        await self._notify_handlers(event)

        event.processed = True

    async def _resolve_conflict(
        self,
        existing: SyncState,
        incoming: SyncEvent,
    ) -> None:
        """Resolve a sync conflict.

        Args:
            existing: Existing sync state
            incoming: Incoming sync event
        """
        logger.warning(
            "Sync conflict detected",
            incident_id=existing.incident_id,
            existing_version=existing.version,
            incoming_version=incoming.payload.get("version"),
        )

        if self._conflict_strategy == ConflictResolutionStrategy.LAST_WRITE_WINS:
            # Accept incoming if newer timestamp
            if incoming.timestamp > existing.last_sync:
                existing.version = incoming.payload.get("version", existing.version + 1)
                existing.last_sync = incoming.timestamp
                await self._notify_handlers(incoming)

        elif self._conflict_strategy == ConflictResolutionStrategy.SOURCE_PRIORITY:
            # Source cluster always wins
            if incoming.source_cluster == existing.source_cluster:
                existing.version = incoming.payload.get("version", existing.version + 1)
                existing.last_sync = incoming.timestamp
                await self._notify_handlers(incoming)

        elif self._conflict_strategy == ConflictResolutionStrategy.MERGE:
            # Attempt to merge (simplified version)
            existing.version = max(
                existing.version,
                incoming.payload.get("version", 0),
            ) + 1
            existing.last_sync = datetime.now(timezone.utc)
            await self._notify_handlers(incoming)

        elif self._conflict_strategy == ConflictResolutionStrategy.MANUAL:
            # Require manual resolution
            raise ConflictError(
                f"Manual resolution required for incident {existing.incident_id}"
            )

    async def _notify_handlers(self, event: SyncEvent) -> None:
        """Notify registered event handlers.

        Args:
            event: Event to notify about
        """
        handlers = self._event_handlers.get(event.event_type, [])
        handlers.extend(self._event_handlers.get("*", []))

        for handler in handlers:
            try:
                handler(event)
            except Exception as e:
                logger.error(
                    "Event handler error",
                    handler=str(handler),
                    error=str(e),
                )

    def register_handler(
        self,
        event_type: str,
        handler: Callable[[SyncEvent], None],
    ) -> None:
        """Register an event handler.

        Args:
            event_type: Event type to handle ("*" for all)
            handler: Handler function
        """
        if event_type not in self._event_handlers:
            self._event_handlers[event_type] = []
        self._event_handlers[event_type].append(handler)

    def unregister_handler(
        self,
        event_type: str,
        handler: Callable[[SyncEvent], None],
    ) -> None:
        """Unregister an event handler.

        Args:
            event_type: Event type
            handler: Handler to remove
        """
        if event_type in self._event_handlers:
            if handler in self._event_handlers[event_type]:
                self._event_handlers[event_type].remove(handler)

    async def propagate_event(
        self,
        incident_id: str,
        event_type: str,
        payload: dict[str, Any],
        target_clusters: list[str] | None = None,
    ) -> list[str]:
        """Propagate an event to related clusters.

        Args:
            incident_id: Related incident ID
            event_type: Type of event
            payload: Event payload
            target_clusters: Specific clusters (None = all from sync state)

        Returns:
            List of clusters that received the event
        """
        if target_clusters is None:
            sync_state = self._sync_states.get(incident_id)
            if sync_state:
                target_clusters = sync_state.synced_clusters
            else:
                target_clusters = []

        if not target_clusters:
            return []

        event = SyncEvent(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            source_cluster=self.local_cluster,
            incident_id=incident_id,
            payload=payload,
        )

        sent_to: list[str] = []
        for cluster_name in target_clusters:
            try:
                await self._send_event(cluster_name, event)
                sent_to.append(cluster_name)
            except Exception as e:
                logger.warning(
                    "Failed to propagate event",
                    cluster=cluster_name,
                    error=str(e),
                )

        return sent_to

    async def correlate_incidents(
        self,
        incident_ids: list[str],
        correlation_id: str | None = None,
    ) -> str:
        """Correlate multiple incidents across clusters.

        Args:
            incident_ids: List of incident IDs to correlate
            correlation_id: Optional correlation ID (generated if not provided)

        Returns:
            Correlation ID
        """
        if correlation_id is None:
            # Generate correlation ID from incident IDs
            combined = ":".join(sorted(incident_ids))
            correlation_id = hashlib.sha256(combined.encode()).hexdigest()[:16]

        logger.info(
            "Correlating incidents",
            correlation_id=correlation_id,
            incident_count=len(incident_ids),
        )

        # Propagate correlation to all clusters with these incidents
        for incident_id in incident_ids:
            await self.propagate_event(
                incident_id=incident_id,
                event_type="incident_correlation",
                payload={
                    "correlation_id": correlation_id,
                    "correlated_incidents": incident_ids,
                },
            )

        return correlation_id

    async def elect_leader(self) -> bool:
        """Attempt to become the sync leader.

        Returns:
            True if this instance became the leader
        """
        # Simple leader election using cluster name hash
        # In production, use a distributed lock (etcd, Redis, etc.)

        available = self.registry.get_available_clusters()
        if not available:
            return False

        # Sort by cluster name for deterministic ordering
        sorted_clusters = sorted(available, key=lambda c: c.name)

        # First available cluster becomes leader
        if sorted_clusters[0].name == self._local_cluster:
            self._is_leader = True
            self._leader_cluster = self._local_cluster
            self._leader_lease_expiry = datetime.now(timezone.utc)

            # Add lease duration (would be refreshed in production)
            from datetime import timedelta
            self._leader_lease_expiry += timedelta(seconds=self._leader_lease_duration)

            logger.info(
                "Elected as sync leader",
                cluster=self._local_cluster,
            )
            return True

        self._is_leader = False
        self._leader_cluster = sorted_clusters[0].name

        logger.debug(
            "Not elected as leader",
            leader=self._leader_cluster,
        )
        return False

    async def refresh_leadership(self) -> bool:
        """Refresh leadership lease.

        Returns:
            True if still leader
        """
        if not self._is_leader:
            return False

        from datetime import timedelta
        self._leader_lease_expiry = datetime.now(timezone.utc) + timedelta(
            seconds=self._leader_lease_duration
        )

        return True

    async def start_sync_loop(self) -> None:
        """Start background sync loop."""
        if self._sync_task is not None:
            return

        self._shutdown_event.clear()
        self._sync_task = asyncio.create_task(self._sync_loop())
        self._leader_task = asyncio.create_task(self._leader_loop())

        logger.info(
            "Started sync loop",
            interval=self._sync_interval,
        )

    async def stop_sync_loop(self) -> None:
        """Stop background sync loop."""
        self._shutdown_event.set()

        for task in [self._sync_task, self._leader_task]:
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        self._sync_task = None
        self._leader_task = None

        logger.info("Stopped sync loop")

    async def _sync_loop(self) -> None:
        """Background sync loop."""
        while not self._shutdown_event.is_set():
            try:
                if self.is_leader:
                    await self._perform_sync()
            except Exception as e:
                logger.error(
                    "Error in sync loop",
                    error=str(e),
                )

            try:
                await asyncio.wait_for(
                    self._shutdown_event.wait(),
                    timeout=self._sync_interval,
                )
            except asyncio.TimeoutError:
                pass

    async def _leader_loop(self) -> None:
        """Background leader election loop."""
        while not self._shutdown_event.is_set():
            try:
                if self._is_leader:
                    await self.refresh_leadership()
                else:
                    await self.elect_leader()
            except Exception as e:
                logger.error(
                    "Error in leader loop",
                    error=str(e),
                )

            try:
                await asyncio.wait_for(
                    self._shutdown_event.wait(),
                    timeout=self._leader_lease_duration / 2,
                )
            except asyncio.TimeoutError:
                pass

    async def _perform_sync(self) -> None:
        """Perform periodic sync operations."""
        # Clean up old events
        cutoff = datetime.now(timezone.utc)
        from datetime import timedelta
        cutoff -= timedelta(hours=self._event_retention_hours)

        self._pending_events = [
            e for e in self._pending_events
            if e.timestamp > cutoff
        ]

        # Process pending events
        for event in self._pending_events:
            if not event.processed:
                await self.receive_event(event)

    def get_sync_state(self, incident_id: str) -> SyncState | None:
        """Get sync state for an incident.

        Args:
            incident_id: Incident identifier

        Returns:
            Sync state or None
        """
        return self._sync_states.get(incident_id)

    def get_all_sync_states(self) -> dict[str, SyncState]:
        """Get all sync states.

        Returns:
            Dictionary of incident ID to sync state
        """
        return self._sync_states.copy()

    def to_dict(self) -> dict[str, Any]:
        """Export sync manager state as dictionary.

        Returns:
            Manager state
        """
        return {
            "local_cluster": self._local_cluster,
            "is_leader": self.is_leader,
            "leader_cluster": self._leader_cluster,
            "conflict_strategy": self._conflict_strategy.value,
            "sync_states": {
                k: v.model_dump() for k, v in self._sync_states.items()
            },
            "pending_events": len(self._pending_events),
        }


class IncidentCorrelator:
    """Correlates incidents across clusters based on patterns and timing.

    Attributes:
        sync_manager: Sync manager for event propagation
        correlation_window_seconds: Time window for correlation
    """

    def __init__(
        self,
        sync_manager: IncidentSyncManager | None = None,
        correlation_window_seconds: int = 300,
    ) -> None:
        """Initialize the correlator.

        Args:
            sync_manager: Sync manager instance
            correlation_window_seconds: Time window for correlation
        """
        self._sync_manager = sync_manager
        self._correlation_window = correlation_window_seconds
        self._correlations: dict[str, set[str]] = {}

    @property
    def sync_manager(self) -> IncidentSyncManager:
        """Get the sync manager."""
        if self._sync_manager is None:
            self._sync_manager = get_sync_manager()
        return self._sync_manager

    def should_correlate(
        self,
        incident1: dict[str, Any],
        incident2: dict[str, Any],
    ) -> bool:
        """Check if two incidents should be correlated.

        Args:
            incident1: First incident data
            incident2: Second incident data

        Returns:
            True if incidents should be correlated
        """
        # Check time proximity
        time1 = incident1.get("created_at")
        time2 = incident2.get("created_at")

        if time1 and time2:
            if isinstance(time1, str):
                time1 = datetime.fromisoformat(time1.replace("Z", "+00:00"))
            if isinstance(time2, str):
                time2 = datetime.fromisoformat(time2.replace("Z", "+00:00"))

            diff = abs((time1 - time2).total_seconds())
            if diff > self._correlation_window:
                return False

        # Check for shared services
        services1 = set(incident1.get("affected_services", []))
        services2 = set(incident2.get("affected_services", []))
        if services1 & services2:
            return True

        # Check for shared namespaces
        ns1 = set(incident1.get("affected_namespaces", []))
        ns2 = set(incident2.get("affected_namespaces", []))
        if ns1 & ns2:
            return True

        # Check for similar alert names
        alerts1 = {a.get("name") for a in incident1.get("alerts", [])}
        alerts2 = {a.get("name") for a in incident2.get("alerts", [])}
        if alerts1 & alerts2:
            return True

        return False

    async def correlate(
        self,
        incident_id: str,
        incident_data: dict[str, Any],
    ) -> list[str]:
        """Find and correlate related incidents.

        Args:
            incident_id: New incident ID
            incident_data: New incident data

        Returns:
            List of correlated incident IDs
        """
        correlated: list[str] = []

        # Check existing sync states for correlation
        for other_id, sync_state in self.sync_manager.get_all_sync_states().items():
            if other_id == incident_id:
                continue

            # Would need to fetch incident data from clusters
            # For now, use a simplified check
            if sync_state.source_cluster != self.sync_manager.local_cluster:
                correlated.append(other_id)

        if correlated:
            # Add to correlation group
            correlation_key = f"corr-{incident_id}"
            self._correlations[correlation_key] = set(correlated + [incident_id])

            # Sync correlation
            await self.sync_manager.correlate_incidents(
                correlated + [incident_id]
            )

        return correlated

    def get_correlated_incidents(self, incident_id: str) -> set[str]:
        """Get all incidents correlated with a given incident.

        Args:
            incident_id: Incident ID to check

        Returns:
            Set of correlated incident IDs
        """
        for correlation_id, incidents in self._correlations.items():
            if incident_id in incidents:
                return incidents - {incident_id}
        return set()


# Singleton instances
_sync_manager: IncidentSyncManager | None = None
_correlator: IncidentCorrelator | None = None


def get_sync_manager() -> IncidentSyncManager:
    """Get the global sync manager.

    Returns:
        The global sync manager instance
    """
    global _sync_manager
    if _sync_manager is None:
        _sync_manager = IncidentSyncManager()
    return _sync_manager


def get_correlator() -> IncidentCorrelator:
    """Get the global incident correlator.

    Returns:
        The global correlator instance
    """
    global _correlator
    if _correlator is None:
        _correlator = IncidentCorrelator()
    return _correlator


def configure_sync(
    local_cluster: str,
    conflict_strategy: ConflictResolutionStrategy = ConflictResolutionStrategy.LAST_WRITE_WINS,
) -> IncidentSyncManager:
    """Configure the global sync manager.

    Args:
        local_cluster: Local cluster name
        conflict_strategy: Conflict resolution strategy

    Returns:
        Configured sync manager
    """
    global _sync_manager
    _sync_manager = IncidentSyncManager(
        local_cluster=local_cluster,
        conflict_strategy=conflict_strategy,
    )
    return _sync_manager
