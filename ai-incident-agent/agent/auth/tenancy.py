"""Multi-Tenancy Management for KubeAI-Ops.

This module provides:
- Namespace-based isolation
- Team-based access control
- Resource filtering by tenant
- Cross-tenant incident visibility (configurable)
- Tenant context management
"""

import asyncio
import logging
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, TypeVar, Generic

from .models import Team, TenancyConfig, User, PermissionScope

logger = logging.getLogger(__name__)

T = TypeVar("T")


class TenantIsolationLevel(str, Enum):
    """Isolation levels for multi-tenancy."""

    NAMESPACE = "namespace"  # Isolation at Kubernetes namespace level
    TEAM = "team"  # Isolation at team level
    CLUSTER = "cluster"  # Isolation at cluster level
    NONE = "none"  # No isolation (single-tenant mode)


class TenancyError(Exception):
    """Base exception for tenancy errors."""

    pass


class CrossTenantAccessError(TenancyError):
    """Raised when attempting to access resources across tenant boundaries."""

    def __init__(
        self,
        user_id: str,
        source_tenant: str,
        target_tenant: str,
        resource_type: str,
        message: str | None = None,
    ):
        self.user_id = user_id
        self.source_tenant = source_tenant
        self.target_tenant = target_tenant
        self.resource_type = resource_type
        super().__init__(
            message
            or f"User {user_id} cannot access {resource_type} in tenant {target_tenant} from {source_tenant}"
        )


class TenantNotFoundError(TenancyError):
    """Raised when a tenant is not found."""

    def __init__(self, tenant_id: str):
        self.tenant_id = tenant_id
        super().__init__(f"Tenant '{tenant_id}' not found")


class NoTenantContextError(TenancyError):
    """Raised when tenant context is required but not set."""

    def __init__(self, message: str = "No tenant context available"):
        super().__init__(message)


@dataclass
class TenantContext:
    """Context for the current tenant scope.

    Holds information about the current user's tenant context,
    including accessible namespaces, clusters, and teams.
    """

    user_id: str
    user_email: str | None = None
    isolation_level: TenantIsolationLevel = TenantIsolationLevel.NAMESPACE

    # Current scope
    current_team_id: str | None = None
    current_namespace: str | None = None
    current_cluster: str | None = None

    # Accessible resources
    accessible_teams: list[str] = field(default_factory=list)
    accessible_namespaces: list[str] = field(default_factory=list)
    accessible_clusters: list[str] = field(default_factory=list)

    # Permissions
    is_super_admin: bool = False
    can_cross_tenant_read: bool = False

    # Request metadata
    request_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def can_access_namespace(self, namespace: str) -> bool:
        """Check if the current context can access a namespace.

        Args:
            namespace: Namespace to check

        Returns:
            True if access is allowed
        """
        if self.is_super_admin:
            return True

        if namespace in self.accessible_namespaces:
            return True

        # Check wildcard patterns
        for ns_pattern in self.accessible_namespaces:
            if ns_pattern.endswith("*"):
                prefix = ns_pattern[:-1]
                if namespace.startswith(prefix):
                    return True

        return False

    def can_access_cluster(self, cluster: str) -> bool:
        """Check if the current context can access a cluster.

        Args:
            cluster: Cluster name to check

        Returns:
            True if access is allowed
        """
        if self.is_super_admin:
            return True

        return "*" in self.accessible_clusters or cluster in self.accessible_clusters

    def can_access_team(self, team_id: str) -> bool:
        """Check if the current context can access a team.

        Args:
            team_id: Team ID to check

        Returns:
            True if access is allowed
        """
        if self.is_super_admin:
            return True

        return team_id in self.accessible_teams

    def get_namespace_filter(self) -> list[str] | None:
        """Get namespace filter for queries.

        Returns:
            List of accessible namespaces, or None if no filtering needed
        """
        if self.is_super_admin:
            return None

        if not self.accessible_namespaces:
            return []

        return self.accessible_namespaces

    def get_team_filter(self) -> list[str] | None:
        """Get team filter for queries.

        Returns:
            List of accessible team IDs, or None if no filtering needed
        """
        if self.is_super_admin:
            return None

        if not self.accessible_teams:
            return []

        return self.accessible_teams

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "user_id": self.user_id,
            "user_email": self.user_email,
            "isolation_level": self.isolation_level.value,
            "current_team_id": self.current_team_id,
            "current_namespace": self.current_namespace,
            "current_cluster": self.current_cluster,
            "accessible_teams": self.accessible_teams,
            "accessible_namespaces": self.accessible_namespaces,
            "accessible_clusters": self.accessible_clusters,
            "is_super_admin": self.is_super_admin,
            "can_cross_tenant_read": self.can_cross_tenant_read,
            "request_id": self.request_id,
            "created_at": self.created_at.isoformat(),
        }


# Context variable for tenant context
_tenant_context: ContextVar[TenantContext | None] = ContextVar(
    "tenant_context", default=None
)


def get_tenant_context() -> TenantContext:
    """Get the current tenant context.

    Returns:
        Current TenantContext

    Raises:
        NoTenantContextError: If no context is set
    """
    ctx = _tenant_context.get()
    if ctx is None:
        raise NoTenantContextError()
    return ctx


def get_optional_tenant_context() -> TenantContext | None:
    """Get the current tenant context if available.

    Returns:
        Current TenantContext or None
    """
    return _tenant_context.get()


def set_tenant_context(context: TenantContext) -> None:
    """Set the current tenant context.

    Args:
        context: TenantContext to set
    """
    _tenant_context.set(context)


def clear_tenant_context() -> None:
    """Clear the current tenant context."""
    _tenant_context.set(None)


class TenantResourceFilter(Generic[T]):
    """Generic filter for tenant-scoped resources."""

    def __init__(self, context: TenantContext):
        self.context = context

    def filter_by_namespace(
        self,
        resources: list[T],
        namespace_getter: callable,
    ) -> list[T]:
        """Filter resources by accessible namespaces.

        Args:
            resources: List of resources to filter
            namespace_getter: Function to get namespace from resource

        Returns:
            Filtered list of resources
        """
        if self.context.is_super_admin:
            return resources

        return [
            r
            for r in resources
            if self.context.can_access_namespace(namespace_getter(r) or "")
        ]

    def filter_by_team(
        self,
        resources: list[T],
        team_getter: callable,
    ) -> list[T]:
        """Filter resources by accessible teams.

        Args:
            resources: List of resources to filter
            team_getter: Function to get team_id from resource

        Returns:
            Filtered list of resources
        """
        if self.context.is_super_admin:
            return resources

        return [
            r
            for r in resources
            if self.context.can_access_team(team_getter(r) or "")
        ]

    def filter_by_cluster(
        self,
        resources: list[T],
        cluster_getter: callable,
    ) -> list[T]:
        """Filter resources by accessible clusters.

        Args:
            resources: List of resources to filter
            cluster_getter: Function to get cluster from resource

        Returns:
            Filtered list of resources
        """
        if self.context.is_super_admin:
            return resources

        return [
            r
            for r in resources
            if self.context.can_access_cluster(cluster_getter(r) or "")
        ]


class TeamStore:
    """In-memory team storage (can be replaced with database implementation)."""

    def __init__(self):
        self._teams: dict[str, Team] = {}
        self._lock = asyncio.Lock()

    async def get(self, team_id: str) -> Team | None:
        """Get a team by ID."""
        async with self._lock:
            return self._teams.get(team_id)

    async def get_by_name(self, name: str) -> Team | None:
        """Get a team by name."""
        async with self._lock:
            for team in self._teams.values():
                if team.name == name:
                    return team
            return None

    async def list_all(self) -> list[Team]:
        """List all teams."""
        async with self._lock:
            return list(self._teams.values())

    async def list_for_user(self, user_id: str) -> list[Team]:
        """List teams a user belongs to."""
        async with self._lock:
            return [t for t in self._teams.values() if t.is_member(user_id)]

    async def save(self, team: Team) -> None:
        """Save a team."""
        async with self._lock:
            self._teams[team.id] = team

    async def delete(self, team_id: str) -> bool:
        """Delete a team."""
        async with self._lock:
            if team_id in self._teams:
                del self._teams[team_id]
                return True
            return False


class TenancyManager:
    """Manager for multi-tenancy operations.

    Handles tenant context creation, validation, and resource filtering.
    """

    def __init__(self, config: TenancyConfig | None = None):
        """Initialize the tenancy manager.

        Args:
            config: Tenancy configuration
        """
        self.config = config or TenancyConfig()
        self.team_store = TeamStore()
        self._isolation_level = TenantIsolationLevel(self.config.isolation_level)

    @property
    def enabled(self) -> bool:
        """Check if tenancy is enabled."""
        return self.config.enabled

    @property
    def isolation_level(self) -> TenantIsolationLevel:
        """Get the current isolation level."""
        return self._isolation_level

    async def create_context(
        self,
        user: User,
        request_id: str | None = None,
        target_team_id: str | None = None,
        target_namespace: str | None = None,
        target_cluster: str | None = None,
    ) -> TenantContext:
        """Create a tenant context for a user.

        Args:
            user: User to create context for
            request_id: Optional request correlation ID
            target_team_id: Optional target team to scope to
            target_namespace: Optional target namespace to scope to
            target_cluster: Optional target cluster to scope to

        Returns:
            Created TenantContext
        """
        if not self.enabled:
            # Return a permissive context when tenancy is disabled
            return TenantContext(
                user_id=user.id,
                user_email=user.email,
                isolation_level=TenantIsolationLevel.NONE,
                is_super_admin=True,
                can_cross_tenant_read=True,
                request_id=request_id,
            )

        # Check for super-admin status
        is_super_admin = await self._is_super_admin(user)

        # Get accessible teams
        user_teams = await self.team_store.list_for_user(user.id)
        accessible_teams = [t.id for t in user_teams]

        # Get accessible namespaces from teams
        accessible_namespaces: list[str] = []
        accessible_clusters: list[str] = []

        for team in user_teams:
            accessible_namespaces.extend(team.namespaces)
            accessible_clusters.extend(team.clusters)

        # Deduplicate
        accessible_namespaces = list(set(accessible_namespaces))
        accessible_clusters = list(set(accessible_clusters))

        # Check cross-tenant read permission
        can_cross_tenant_read = self.config.allow_cross_tenant_read
        for role in user.get_active_roles():
            if role.role_name in self.config.cross_tenant_roles:
                can_cross_tenant_read = True
                break

        # Validate target scope if provided
        current_team_id = target_team_id
        current_namespace = target_namespace
        current_cluster = target_cluster

        if target_team_id and not is_super_admin:
            if target_team_id not in accessible_teams:
                raise CrossTenantAccessError(
                    user_id=user.id,
                    source_tenant=",".join(accessible_teams) or "none",
                    target_tenant=target_team_id,
                    resource_type="team",
                )

        if target_namespace and not is_super_admin:
            namespace_accessible = any(
                target_namespace == ns
                or (ns.endswith("*") and target_namespace.startswith(ns[:-1]))
                for ns in accessible_namespaces
            )
            if not namespace_accessible:
                raise CrossTenantAccessError(
                    user_id=user.id,
                    source_tenant=",".join(accessible_namespaces) or "none",
                    target_tenant=target_namespace,
                    resource_type="namespace",
                )

        context = TenantContext(
            user_id=user.id,
            user_email=user.email,
            isolation_level=self._isolation_level,
            current_team_id=current_team_id,
            current_namespace=current_namespace,
            current_cluster=current_cluster,
            accessible_teams=accessible_teams,
            accessible_namespaces=accessible_namespaces,
            accessible_clusters=accessible_clusters,
            is_super_admin=is_super_admin,
            can_cross_tenant_read=can_cross_tenant_read,
            request_id=request_id,
        )

        return context

    async def _is_super_admin(self, user: User) -> bool:
        """Check if user is a super-admin.

        Args:
            user: User to check

        Returns:
            True if user is super-admin
        """
        # Check role assignments
        for role in user.get_active_roles():
            if role.role_name == "super-admin":
                return True
            if role.scope == PermissionScope.GLOBAL:
                return True

        return False

    async def validate_access(
        self,
        context: TenantContext,
        resource_type: str,
        resource_namespace: str | None = None,
        resource_team_id: str | None = None,
        resource_cluster: str | None = None,
    ) -> bool:
        """Validate access to a resource.

        Args:
            context: Tenant context
            resource_type: Type of resource
            resource_namespace: Resource's namespace
            resource_team_id: Resource's team ID
            resource_cluster: Resource's cluster

        Returns:
            True if access is allowed
        """
        if not self.enabled:
            return True

        if context.is_super_admin:
            return True

        # Check based on isolation level
        if self._isolation_level == TenantIsolationLevel.NAMESPACE:
            if resource_namespace:
                return context.can_access_namespace(resource_namespace)
            return True

        elif self._isolation_level == TenantIsolationLevel.TEAM:
            if resource_team_id:
                return context.can_access_team(resource_team_id)
            return True

        elif self._isolation_level == TenantIsolationLevel.CLUSTER:
            if resource_cluster:
                return context.can_access_cluster(resource_cluster)
            return True

        return True

    async def require_access(
        self,
        context: TenantContext,
        resource_type: str,
        resource_namespace: str | None = None,
        resource_team_id: str | None = None,
        resource_cluster: str | None = None,
    ) -> None:
        """Require access to a resource, raising if denied.

        Args:
            context: Tenant context
            resource_type: Type of resource
            resource_namespace: Resource's namespace
            resource_team_id: Resource's team ID
            resource_cluster: Resource's cluster

        Raises:
            CrossTenantAccessError: If access is denied
        """
        has_access = await self.validate_access(
            context,
            resource_type,
            resource_namespace,
            resource_team_id,
            resource_cluster,
        )

        if not has_access:
            target = resource_namespace or resource_team_id or resource_cluster or "unknown"
            source = (
                context.current_namespace
                or context.current_team_id
                or "none"
            )
            raise CrossTenantAccessError(
                user_id=context.user_id,
                source_tenant=source,
                target_tenant=target,
                resource_type=resource_type,
            )

    def create_filter(self, context: TenantContext) -> TenantResourceFilter:
        """Create a resource filter for the tenant context.

        Args:
            context: Tenant context

        Returns:
            TenantResourceFilter for filtering resources
        """
        return TenantResourceFilter(context)

    async def get_team(self, team_id: str) -> Team:
        """Get a team by ID.

        Args:
            team_id: Team ID

        Returns:
            Team

        Raises:
            TenantNotFoundError: If team not found
        """
        team = await self.team_store.get(team_id)
        if not team:
            raise TenantNotFoundError(team_id)
        return team

    async def create_team(
        self,
        name: str,
        display_name: str,
        namespaces: list[str] | None = None,
        clusters: list[str] | None = None,
        description: str = "",
    ) -> Team:
        """Create a new team.

        Args:
            name: Unique team name
            display_name: Human-readable name
            namespaces: Kubernetes namespaces for the team
            clusters: Kubernetes clusters for the team
            description: Team description

        Returns:
            Created Team
        """
        team = Team(
            name=name,
            display_name=display_name or name,
            description=description,
            namespaces=namespaces or [],
            clusters=clusters or ["*"],
        )
        await self.team_store.save(team)
        logger.info(f"Created team: {team.name} (ID: {team.id})")
        return team

    async def add_team_member(
        self,
        team_id: str,
        user_id: str,
        role: str = "member",
        is_lead: bool = False,
    ) -> Team:
        """Add a member to a team.

        Args:
            team_id: Team ID
            user_id: User ID to add
            role: Role within team
            is_lead: Whether user is team lead

        Returns:
            Updated Team

        Raises:
            TenantNotFoundError: If team not found
        """
        team = await self.get_team(team_id)

        from .models import TeamMember

        if not team.is_member(user_id):
            member = TeamMember(
                user_id=user_id,
                role=role,
                is_lead=is_lead,
            )
            team.members.append(member)
            team.updated_at = datetime.now(timezone.utc)
            await self.team_store.save(team)
            logger.info(f"Added user {user_id} to team {team.name}")

        return team

    async def remove_team_member(self, team_id: str, user_id: str) -> Team:
        """Remove a member from a team.

        Args:
            team_id: Team ID
            user_id: User ID to remove

        Returns:
            Updated Team

        Raises:
            TenantNotFoundError: If team not found
        """
        team = await self.get_team(team_id)
        team.members = [m for m in team.members if m.user_id != user_id]
        team.updated_at = datetime.now(timezone.utc)
        await self.team_store.save(team)
        logger.info(f"Removed user {user_id} from team {team.name}")
        return team

    async def update_team_namespaces(
        self,
        team_id: str,
        namespaces: list[str],
    ) -> Team:
        """Update team's accessible namespaces.

        Args:
            team_id: Team ID
            namespaces: New list of namespaces

        Returns:
            Updated Team

        Raises:
            TenantNotFoundError: If team not found
        """
        team = await self.get_team(team_id)
        team.namespaces = namespaces
        team.updated_at = datetime.now(timezone.utc)
        await self.team_store.save(team)
        logger.info(f"Updated namespaces for team {team.name}: {namespaces}")
        return team

    def build_query_filter(
        self,
        context: TenantContext,
    ) -> dict[str, Any]:
        """Build a query filter dict for database queries.

        Args:
            context: Tenant context

        Returns:
            Dict with filter conditions
        """
        if not self.enabled or context.is_super_admin:
            return {}

        filters: dict[str, Any] = {}

        if self._isolation_level == TenantIsolationLevel.NAMESPACE:
            ns_filter = context.get_namespace_filter()
            if ns_filter is not None:
                filters["namespace__in"] = ns_filter

        elif self._isolation_level == TenantIsolationLevel.TEAM:
            team_filter = context.get_team_filter()
            if team_filter is not None:
                filters["team_id__in"] = team_filter

        return filters


# Global tenancy manager instance
_tenancy_manager: TenancyManager | None = None


def get_tenancy_manager() -> TenancyManager:
    """Get the global tenancy manager instance."""
    global _tenancy_manager
    if _tenancy_manager is None:
        _tenancy_manager = TenancyManager()
    return _tenancy_manager


def initialize_tenancy(config: TenancyConfig) -> TenancyManager:
    """Initialize the global tenancy manager with configuration.

    Args:
        config: Tenancy configuration

    Returns:
        Initialized TenancyManager
    """
    global _tenancy_manager
    _tenancy_manager = TenancyManager(config)
    return _tenancy_manager
