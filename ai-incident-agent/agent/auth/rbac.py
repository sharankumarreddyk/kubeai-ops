"""RBAC (Role-Based Access Control) Engine for KubeAI-Ops.

This module provides:
- Permission definitions for all system resources
- Built-in role definitions
- Permission checking with caching
- Role inheritance support
"""

import asyncio
import logging
from datetime import datetime, timezone
from enum import Enum
from functools import lru_cache
from typing import Any

from .models import (
    Permission,
    PermissionCondition,
    PermissionScope,
    Role,
    RBACConfig,
    User,
    UserRole,
)

logger = logging.getLogger(__name__)


class RBACError(Exception):
    """Base exception for RBAC errors."""

    pass


class PermissionDeniedError(RBACError):
    """Raised when a user lacks required permission."""

    def __init__(
        self,
        user_id: str,
        permission: str,
        resource: str | None = None,
        message: str | None = None,
    ):
        self.user_id = user_id
        self.permission = permission
        self.resource = resource
        super().__init__(
            message or f"User {user_id} lacks permission '{permission}'"
            + (f" on resource {resource}" if resource else "")
        )


class RoleNotFoundError(RBACError):
    """Raised when a role is not found."""

    def __init__(self, role_name: str):
        self.role_name = role_name
        super().__init__(f"Role '{role_name}' not found")


class PermissionDefinitions:
    """Standard permission definitions for the system."""

    # Incident permissions
    INCIDENTS_READ = Permission(
        resource="incidents",
        action="read",
        description="View incidents",
    )
    INCIDENTS_WRITE = Permission(
        resource="incidents",
        action="write",
        description="Create and update incidents",
    )
    INCIDENTS_RESOLVE = Permission(
        resource="incidents",
        action="resolve",
        description="Resolve incidents",
    )
    INCIDENTS_DELETE = Permission(
        resource="incidents",
        action="delete",
        description="Delete incidents",
    )

    # Runbook permissions
    RUNBOOKS_READ = Permission(
        resource="runbooks",
        action="read",
        description="View runbooks",
    )
    RUNBOOKS_WRITE = Permission(
        resource="runbooks",
        action="write",
        description="Create and edit runbooks",
    )
    RUNBOOKS_EXECUTE = Permission(
        resource="runbooks",
        action="execute",
        description="Execute runbooks",
    )
    RUNBOOKS_DELETE = Permission(
        resource="runbooks",
        action="delete",
        description="Delete runbooks",
    )

    # Remediation permissions
    REMEDIATION_VIEW = Permission(
        resource="remediation",
        action="view",
        description="View remediation actions",
    )
    REMEDIATION_APPROVE = Permission(
        resource="remediation",
        action="approve",
        description="Approve remediation actions",
    )
    REMEDIATION_EXECUTE = Permission(
        resource="remediation",
        action="execute",
        description="Execute remediation actions",
    )
    REMEDIATION_CANCEL = Permission(
        resource="remediation",
        action="cancel",
        description="Cancel remediation actions",
    )

    # Settings permissions
    SETTINGS_READ = Permission(
        resource="settings",
        action="read",
        description="View system settings",
    )
    SETTINGS_WRITE = Permission(
        resource="settings",
        action="write",
        description="Modify system settings",
    )

    # Cluster permissions
    CLUSTERS_READ = Permission(
        resource="clusters",
        action="read",
        description="View cluster information",
    )
    CLUSTERS_MANAGE = Permission(
        resource="clusters",
        action="manage",
        description="Manage cluster configurations",
    )

    # Alert permissions
    ALERTS_READ = Permission(
        resource="alerts",
        action="read",
        description="View alerts",
    )
    ALERTS_ACKNOWLEDGE = Permission(
        resource="alerts",
        action="acknowledge",
        description="Acknowledge alerts",
    )
    ALERTS_SILENCE = Permission(
        resource="alerts",
        action="silence",
        description="Silence alerts",
    )

    # Team management permissions
    TEAMS_READ = Permission(
        resource="teams",
        action="read",
        description="View team information",
    )
    TEAMS_WRITE = Permission(
        resource="teams",
        action="write",
        description="Create and modify teams",
    )
    TEAMS_DELETE = Permission(
        resource="teams",
        action="delete",
        description="Delete teams",
    )

    # User management permissions
    USERS_READ = Permission(
        resource="users",
        action="read",
        description="View user information",
    )
    USERS_WRITE = Permission(
        resource="users",
        action="write",
        description="Create and modify users",
    )
    USERS_DELETE = Permission(
        resource="users",
        action="delete",
        description="Delete users",
    )

    # Audit permissions
    AUDIT_READ = Permission(
        resource="audit",
        action="read",
        description="View audit logs",
    )

    # Wildcard permission for super-admin
    ALL_PERMISSIONS = Permission(
        resource="*",
        action="*",
        description="Full access to all resources",
    )

    @classmethod
    def get_all(cls) -> list[Permission]:
        """Get all defined permissions."""
        return [
            getattr(cls, attr)
            for attr in dir(cls)
            if isinstance(getattr(cls, attr), Permission)
        ]

    @classmethod
    def get_by_name(cls, name: str) -> Permission | None:
        """Get permission by name (resource:action format)."""
        for perm in cls.get_all():
            if perm.name == name:
                return perm
        return None


class BuiltInRoles:
    """Built-in role definitions."""

    VIEWER = Role(
        id="role-viewer",
        name="viewer",
        display_name="Viewer",
        description="Read-only access to incidents and runbooks",
        permissions=[
            PermissionDefinitions.INCIDENTS_READ,
            PermissionDefinitions.RUNBOOKS_READ,
            PermissionDefinitions.REMEDIATION_VIEW,
            PermissionDefinitions.ALERTS_READ,
            PermissionDefinitions.CLUSTERS_READ,
            PermissionDefinitions.TEAMS_READ,
        ],
        scope=PermissionScope.TEAM,
        is_system=True,
    )

    OPERATOR = Role(
        id="role-operator",
        name="operator",
        display_name="Operator",
        description="Can view and resolve incidents",
        permissions=[
            # Include viewer permissions
            PermissionDefinitions.INCIDENTS_READ,
            PermissionDefinitions.RUNBOOKS_READ,
            PermissionDefinitions.REMEDIATION_VIEW,
            PermissionDefinitions.ALERTS_READ,
            PermissionDefinitions.CLUSTERS_READ,
            PermissionDefinitions.TEAMS_READ,
            # Operator-specific permissions
            PermissionDefinitions.INCIDENTS_RESOLVE,
            PermissionDefinitions.ALERTS_ACKNOWLEDGE,
            PermissionDefinitions.ALERTS_SILENCE,
        ],
        inherits_from=["viewer"],
        scope=PermissionScope.TEAM,
        is_system=True,
    )

    DEVELOPER = Role(
        id="role-developer",
        name="developer",
        display_name="Developer",
        description="Can execute runbooks and approve remediations",
        permissions=[
            # Include operator permissions
            PermissionDefinitions.INCIDENTS_READ,
            PermissionDefinitions.RUNBOOKS_READ,
            PermissionDefinitions.REMEDIATION_VIEW,
            PermissionDefinitions.ALERTS_READ,
            PermissionDefinitions.CLUSTERS_READ,
            PermissionDefinitions.TEAMS_READ,
            PermissionDefinitions.INCIDENTS_RESOLVE,
            PermissionDefinitions.ALERTS_ACKNOWLEDGE,
            PermissionDefinitions.ALERTS_SILENCE,
            # Developer-specific permissions
            PermissionDefinitions.RUNBOOKS_EXECUTE,
            PermissionDefinitions.REMEDIATION_APPROVE,
        ],
        inherits_from=["operator"],
        scope=PermissionScope.TEAM,
        is_system=True,
    )

    ADMIN = Role(
        id="role-admin",
        name="admin",
        display_name="Administrator",
        description="Full access to team resources",
        permissions=[
            # All incident permissions
            PermissionDefinitions.INCIDENTS_READ,
            PermissionDefinitions.INCIDENTS_WRITE,
            PermissionDefinitions.INCIDENTS_RESOLVE,
            PermissionDefinitions.INCIDENTS_DELETE,
            # All runbook permissions
            PermissionDefinitions.RUNBOOKS_READ,
            PermissionDefinitions.RUNBOOKS_WRITE,
            PermissionDefinitions.RUNBOOKS_EXECUTE,
            PermissionDefinitions.RUNBOOKS_DELETE,
            # All remediation permissions
            PermissionDefinitions.REMEDIATION_VIEW,
            PermissionDefinitions.REMEDIATION_APPROVE,
            PermissionDefinitions.REMEDIATION_EXECUTE,
            PermissionDefinitions.REMEDIATION_CANCEL,
            # All alert permissions
            PermissionDefinitions.ALERTS_READ,
            PermissionDefinitions.ALERTS_ACKNOWLEDGE,
            PermissionDefinitions.ALERTS_SILENCE,
            # Cluster and settings read
            PermissionDefinitions.CLUSTERS_READ,
            PermissionDefinitions.SETTINGS_READ,
            # Team management
            PermissionDefinitions.TEAMS_READ,
            PermissionDefinitions.TEAMS_WRITE,
            PermissionDefinitions.USERS_READ,
        ],
        inherits_from=["developer"],
        scope=PermissionScope.TEAM,
        is_system=True,
    )

    SUPER_ADMIN = Role(
        id="role-super-admin",
        name="super-admin",
        display_name="Super Administrator",
        description="Full access to all resources across all teams",
        permissions=[PermissionDefinitions.ALL_PERMISSIONS],
        scope=PermissionScope.GLOBAL,
        is_system=True,
    )

    @classmethod
    def get_all(cls) -> list[Role]:
        """Get all built-in roles."""
        return [
            cls.VIEWER,
            cls.OPERATOR,
            cls.DEVELOPER,
            cls.ADMIN,
            cls.SUPER_ADMIN,
        ]

    @classmethod
    def get_by_name(cls, name: str) -> Role | None:
        """Get a built-in role by name."""
        for role in cls.get_all():
            if role.name == name:
                return role
        return None


class PermissionCache:
    """Thread-safe permission cache with TTL."""

    def __init__(self, ttl_seconds: int = 300):
        self._cache: dict[str, tuple[set[str], datetime]] = {}
        self._ttl_seconds = ttl_seconds
        self._lock = asyncio.Lock()

    async def get(self, user_id: str) -> set[str] | None:
        """Get cached permissions for a user."""
        async with self._lock:
            if user_id not in self._cache:
                return None
            permissions, cached_at = self._cache[user_id]
            age = (datetime.now(timezone.utc) - cached_at).total_seconds()
            if age > self._ttl_seconds:
                del self._cache[user_id]
                return None
            return permissions

    async def set(self, user_id: str, permissions: set[str]) -> None:
        """Cache permissions for a user."""
        async with self._lock:
            self._cache[user_id] = (permissions, datetime.now(timezone.utc))

    async def invalidate(self, user_id: str) -> None:
        """Invalidate cache for a user."""
        async with self._lock:
            self._cache.pop(user_id, None)

    async def clear(self) -> None:
        """Clear all cached permissions."""
        async with self._lock:
            self._cache.clear()


class RBACEngine:
    """RBAC enforcement engine.

    Provides permission checking, role management, and caching.
    """

    def __init__(self, config: RBACConfig | None = None):
        """Initialize the RBAC engine.

        Args:
            config: RBAC configuration
        """
        self.config = config or RBACConfig()
        self._custom_roles: dict[str, Role] = {}
        self._cache = PermissionCache(ttl_seconds=self.config.cache_ttl_seconds)
        self._role_hierarchy: dict[str, set[str]] = {}
        self._build_role_hierarchy()

    def _build_role_hierarchy(self) -> None:
        """Build the role inheritance hierarchy."""
        # Add built-in roles to hierarchy
        for role in BuiltInRoles.get_all():
            self._role_hierarchy[role.name] = set()
            for parent_name in role.inherits_from:
                self._role_hierarchy[role.name].add(parent_name)

        # Add custom hierarchy from config
        for role_name, parents in self.config.role_hierarchy.items():
            if role_name not in self._role_hierarchy:
                self._role_hierarchy[role_name] = set()
            self._role_hierarchy[role_name].update(parents)

    def register_role(self, role: Role) -> None:
        """Register a custom role.

        Args:
            role: Role to register
        """
        self._custom_roles[role.name] = role
        if role.inherits_from:
            self._role_hierarchy[role.name] = set(role.inherits_from)

    def get_role(self, name: str) -> Role:
        """Get a role by name.

        Args:
            name: Role name

        Returns:
            The role definition

        Raises:
            RoleNotFoundError: If role is not found
        """
        # Check custom roles first
        if name in self._custom_roles:
            return self._custom_roles[name]
        # Check built-in roles
        role = BuiltInRoles.get_by_name(name)
        if role:
            return role
        raise RoleNotFoundError(name)

    def get_all_roles(self) -> list[Role]:
        """Get all available roles (built-in and custom)."""
        roles = list(BuiltInRoles.get_all())
        roles.extend(self._custom_roles.values())
        return roles

    def _get_inherited_roles(self, role_name: str, visited: set[str] | None = None) -> set[str]:
        """Get all roles inherited by a role (recursive).

        Args:
            role_name: Role to get inheritance for
            visited: Set of already visited roles (for cycle detection)

        Returns:
            Set of inherited role names
        """
        if visited is None:
            visited = set()

        if role_name in visited:
            return set()  # Prevent cycles

        visited.add(role_name)
        inherited = set()

        if role_name in self._role_hierarchy:
            for parent_name in self._role_hierarchy[role_name]:
                inherited.add(parent_name)
                inherited.update(self._get_inherited_roles(parent_name, visited))

        return inherited

    def _get_role_permissions(self, role_name: str) -> set[str]:
        """Get all permissions for a role including inherited permissions.

        Args:
            role_name: Role name

        Returns:
            Set of permission names
        """
        try:
            role = self.get_role(role_name)
        except RoleNotFoundError:
            return set()

        permissions = {perm.name for perm in role.permissions}

        # Add inherited permissions
        for inherited_role_name in self._get_inherited_roles(role_name):
            try:
                inherited_role = self.get_role(inherited_role_name)
                permissions.update(perm.name for perm in inherited_role.permissions)
            except RoleNotFoundError:
                continue

        return permissions

    async def get_user_permissions(
        self,
        user: User,
        scope_filter: PermissionScope | None = None,
        team_id: str | None = None,
        namespace: str | None = None,
    ) -> set[str]:
        """Get all permissions for a user.

        Args:
            user: User to get permissions for
            scope_filter: Optional scope to filter by
            team_id: Optional team to filter by
            namespace: Optional namespace to filter by

        Returns:
            Set of permission names
        """
        # Check cache
        cache_key = f"{user.id}:{scope_filter}:{team_id}:{namespace}"
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return cached

        permissions: set[str] = set()

        for user_role in user.get_active_roles():
            # Apply scope filtering
            if scope_filter and user_role.scope != scope_filter:
                # Global scope always applies
                if user_role.scope != PermissionScope.GLOBAL:
                    continue

            # Apply team filtering
            if team_id and user_role.team_id and user_role.team_id != team_id:
                if user_role.scope != PermissionScope.GLOBAL:
                    continue

            # Apply namespace filtering
            if namespace and user_role.namespace and user_role.namespace != namespace:
                if user_role.scope not in (PermissionScope.GLOBAL, PermissionScope.TEAM):
                    continue

            # Get permissions for this role
            role_perms = self._get_role_permissions(user_role.role_name)
            permissions.update(role_perms)

        # Apply group mappings
        for group in user.groups:
            if group in self.config.group_mappings:
                mapped_role = self.config.group_mappings[group]
                role_perms = self._get_role_permissions(mapped_role)
                permissions.update(role_perms)

            # Check super-admin groups
            if group in self.config.super_admin_groups:
                permissions.add("*:*")

        # Cache result
        await self._cache.set(cache_key, permissions)
        return permissions

    async def check_permission(
        self,
        user: User,
        resource: str,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> bool:
        """Check if a user has a specific permission.

        Args:
            user: User to check
            resource: Resource type
            action: Action on resource
            context: Optional context for conditional permissions

        Returns:
            True if user has permission
        """
        if not self.config.enabled:
            return True

        if not user.is_active:
            return False

        # Get team and namespace from context
        team_id = context.get("team_id") if context else None
        namespace = context.get("namespace") if context else None

        permissions = await self.get_user_permissions(
            user,
            team_id=team_id,
            namespace=namespace,
        )

        # Check for wildcard permission
        if "*:*" in permissions:
            return True

        # Check for exact match
        permission_name = f"{resource}:{action}"
        if permission_name in permissions:
            return True

        # Check for resource wildcard
        if f"{resource}:*" in permissions:
            return True

        # Check for action wildcard
        if f"*:{action}" in permissions:
            return True

        return False

    async def require_permission(
        self,
        user: User,
        resource: str,
        action: str,
        context: dict[str, Any] | None = None,
        resource_id: str | None = None,
    ) -> None:
        """Require a user to have a permission, raising if not.

        Args:
            user: User to check
            resource: Resource type
            action: Action on resource
            context: Optional context
            resource_id: Optional resource ID for error message

        Raises:
            PermissionDeniedError: If user lacks permission
        """
        has_permission = await self.check_permission(user, resource, action, context)
        if not has_permission:
            raise PermissionDeniedError(
                user_id=user.id,
                permission=f"{resource}:{action}",
                resource=resource_id,
            )

    async def check_role(
        self,
        user: User,
        role_name: str,
        scope: PermissionScope | None = None,
        team_id: str | None = None,
    ) -> bool:
        """Check if a user has a specific role.

        Args:
            user: User to check
            role_name: Role name to check
            scope: Optional scope filter
            team_id: Optional team filter

        Returns:
            True if user has the role
        """
        if not self.config.enabled:
            return True

        # Check direct role assignment
        if user.has_role(role_name, scope):
            return True

        # Check via group mappings
        for group in user.groups:
            if self.config.group_mappings.get(group) == role_name:
                return True

        # Check inherited roles
        for user_role in user.get_active_roles():
            if team_id and user_role.team_id != team_id:
                if user_role.scope != PermissionScope.GLOBAL:
                    continue

            inherited = self._get_inherited_roles(user_role.role_name)
            if role_name in inherited:
                return True

        return False

    async def invalidate_user_cache(self, user_id: str) -> None:
        """Invalidate permission cache for a user.

        Args:
            user_id: User ID to invalidate
        """
        await self._cache.invalidate(user_id)

    async def clear_cache(self) -> None:
        """Clear all permission caches."""
        await self._cache.clear()

    def get_default_role(self) -> Role:
        """Get the default role for new users."""
        try:
            return self.get_role(self.config.default_role)
        except RoleNotFoundError:
            return BuiltInRoles.VIEWER

    def map_groups_to_roles(self, groups: list[str]) -> list[str]:
        """Map OIDC groups to role names.

        Args:
            groups: List of OIDC groups

        Returns:
            List of mapped role names
        """
        roles = []
        for group in groups:
            if group in self.config.group_mappings:
                roles.append(self.config.group_mappings[group])
            if group in self.config.super_admin_groups:
                roles.append("super-admin")
        return list(set(roles))

    def create_permission(
        self,
        resource: str,
        action: str,
        description: str = "",
        conditions: list[dict[str, Any]] | None = None,
    ) -> Permission:
        """Create a new permission.

        Args:
            resource: Resource type
            action: Action on resource
            description: Human-readable description
            conditions: Optional list of condition definitions

        Returns:
            Created Permission object
        """
        perm_conditions = []
        if conditions:
            for cond in conditions:
                perm_conditions.append(PermissionCondition(**cond))

        return Permission(
            resource=resource,
            action=action,
            description=description,
            conditions=perm_conditions,
        )

    def create_role(
        self,
        name: str,
        display_name: str,
        description: str,
        permission_names: list[str],
        inherits_from: list[str] | None = None,
        scope: PermissionScope = PermissionScope.TEAM,
    ) -> Role:
        """Create a new role from permission names.

        Args:
            name: Unique role name
            display_name: Human-readable name
            description: Role description
            permission_names: List of permission names (resource:action format)
            inherits_from: List of parent role names
            scope: Default scope for the role

        Returns:
            Created Role object
        """
        permissions = []
        for perm_name in permission_names:
            if ":" in perm_name:
                resource, action = perm_name.split(":", 1)
                permissions.append(
                    Permission(resource=resource, action=action)
                )
            else:
                # Assume it's a permission constant name
                perm = PermissionDefinitions.get_by_name(perm_name)
                if perm:
                    permissions.append(perm)

        return Role(
            name=name,
            display_name=display_name,
            description=description,
            permissions=permissions,
            inherits_from=inherits_from or [],
            scope=scope,
        )


# Global RBAC engine instance
_rbac_engine: RBACEngine | None = None


def get_rbac_engine() -> RBACEngine:
    """Get the global RBAC engine instance."""
    global _rbac_engine
    if _rbac_engine is None:
        _rbac_engine = RBACEngine()
    return _rbac_engine


def initialize_rbac(config: RBACConfig) -> RBACEngine:
    """Initialize the global RBAC engine with configuration.

    Args:
        config: RBAC configuration

    Returns:
        Initialized RBACEngine
    """
    global _rbac_engine
    _rbac_engine = RBACEngine(config)
    return _rbac_engine
